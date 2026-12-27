"""Exercise the registered organizer on the synthetic schedule, before any layout."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import validate
import brief_graph as bg
from agents import commission_design
from core.store import Store
from core.tools import ToolError
from layout_engine.clinical_access import role
from layout_engine.clinical_routes import clinical_witness
from layout_engine.validation import fingerprint
from mediplan import load_prompt
from tools.clinical import TERMS
from tools.commission_contract import compile_project
from tools.commission_floor import compile_floor
from tools.group_brief import make, forecast

HERE = Path(__file__).resolve().parent


def project_for(graph, rooms):
    # TERMS only. clinical.classify would load training floor polygons via reference().
    # No inferred trips from the synthetic script's representative room IDs.
    frozen = bg.read(bg.LARGE)["project"]
    gates = {}
    for trip in frozen["trips"]:
        who = role(trip["role"])
        assert gates.setdefault(trip["gate"], who) == who
    site = frozen["layout_site"]
    for gate in site["entrance_anchors"]:
        gate.update(role=gates[gate["id"]], primary=gate["id"] == "main")
    schedule = []
    for key, item in frozen["rooms"].items():
        label = rooms[key]["name"]
        kind = next((t for word, t in TERMS.items() if label.endswith(word)
                     and (word != "机房" or item["zone"] == "Z03")), "unknown")
        schedule.append(dict(key=key, name=item["name"], kind=kind, group=item["service"], count=1,
                             places=item["places"], area=item["area"], min_area=item["area"],
                             max_area=item["cap"], mindim=item["short"]))
    contract = dict(version="commission/1", mode="detailed", source=graph["source"]["sha256"],
                    schedule=schedule)
    project = dict(layout_site=site, commission_contract=contract)
    compiled = compile_project(project)
    ids = {item["source_row"]: k for k, item in compiled["rooms"].items()}
    assert set(ids) == rooms.keys() and len(ids) == len(compiled["rooms"])
    assert sum(r["area"] for r in compiled["rooms"].values()) == frozen["brief"]["room_net"]
    assert {k: row["point"] for k, row in compiled["entrances"].items()} == {
        e["id"]: e["point"] for e in site["entrance_anchors"]}
    problem = project | dict(source_contract=compiled, rooms=compiled["rooms"], whole_design=True)
    brief = make({"project": 1}, problem=problem, prediction=forecast(compiled["rooms"], model="none"))
    return project, brief, ids


def trial_args(contract):
    # Explicit, reversible organizing proposals only; no group -> room edges.
    by_gate = {k: "arrival_" + k for k in contract["entrances"]}
    centers = {g: by_gate["main"] for g in contract["groups"]}
    for gate, groups in (("emergency", ["N", "O", "P", "AC"]), ("inpatient", ["Q", "R", "T"])):
        for g in groups:
            assert g in centers
            centers[g] = by_gate[gate]
    return dict(brief_revision=1, expected_revision=0, decision="离线分组兼容性探针，未采纳几何或门位。",
                groups=centers, entrances=by_gate, review=[],
                public_links=[[by_gate["main"], by_gate[k]] for k in ("emergency", "inpatient")],
                nodes=[dict(id=by_gate[k], role=v["role"]) for k, v in contract["entrances"].items()])


def organize(graph, rooms, scopes):
    project, brief, ids = project_for(graph, rooms)
    problem = brief["problem"]
    contract = problem["source_contract"]
    args = trial_args(contract)
    decisions = []
    declined = []
    for s in scopes:
        offices = [ids[k] for k in s["office"] if problem["rooms"][ids[k]]["kind"] in ("staff_support", "office")]
        assert len(s["waiting"]) == len(offices) == 1
        declined.extend(ids[k] for k in s["office"] if ids[k] not in offices)
        decisions.append(dict(waiting=ids[s["waiting"][0]], office=offices[0],
                              clinics=[ids[k] for k in s["clinics"]], level="prefer", mode="shared",
                              basis=" + ".join(s["basis"]) + " 同科服务建议，仅复核。"))
    with TemporaryDirectory(dir=HERE) as tmp:
        store = Store(Path(tmp) / "probe.sqlite3")
        store.seed(dict(project=project, design_brief=brief))
        rt = commission_design.runtime(None, store, load_prompt)
        assert "organize_ground_floor" in rt.agents["topology"].tools
        tool = rt.tools["organize_ground_floor"]

        def run(parameters):
            validate(parameters, tool.parameters)
            result = tool.run(parameters, store.read)["intent"]
            assert result["binding"] == fingerprint({k: v for k, v in result.items() if k != "binding"})
            return result

        old = run(args)
        rejected = []
        for key in declined:
            service = problem["rooms"][key]["service"]
            row, = [d for d, s in zip(decisions, scopes) if s["service"] == service]
            try:
                run(args | dict(clinical_routes=[row | dict(office=key)]))
            except ToolError as exc:
                if exc.code != "clinical_route":
                    raise
                print("clinical_role_rejected", key, str(exc), flush=True)
                rejected.append(key)
            else:
                raise AssertionError(f"unverified office accepted {key}")
        new = run(args | dict(clinical_routes=decisions))
        assert store.read(["ground_organization"])["ground_organization"][0] == 0
    assert set(new["room_nodes"]) == set(ids.values())
    assert {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)} == {"clinical_routes", "binding"}
    first, second = (compile_floor(problem, draft) for draft in (old, new))
    assert first["graph"]["nodes"] == second["graph"]["nodes"] and first["sizes"] == second["sizes"]
    edges = second["graph"]["relations"]
    extra = [e for e in edges if "clinical_route" in e]
    assert [e for e in edges if "clinical_route" not in e] == first["graph"]["relations"]
    assert all(e["level"] == "prefer" and e["type"] == "reachable" and e["roles"] == ["staff"] for e in extra)
    expected = Counter((d["office"], d["waiting"], k) for d in decisions for k in d["clinics"])
    assert Counter((e["a"], e["clinical_route"]["waiting"], e["b"]) for e in extra) == expected
    # Probe the *same* suggested endpoints in each graph. A reachable request does
    # not establish a staff path; the witness admits only authorized mandatory cuts.
    def access(graph):
        return dict(nodes=len(graph["nodes"]),
                    mandatory=Counter(e["type"] for e in graph["relations"] if e["level"] == "must"),
                    witnessed=sorted(e["b"] for e in extra if clinical_witness(graph, e)))

    old_access, new_access = access(first["graph"]), access(second["graph"])
    assert old_access == new_access
    left = sorted(k for k, r in rooms.items() if r["role"] == "consultation"
                  and ids[k] not in {e["b"] for e in extra})
    summary = dict(
        entry="agents.commission_design.runtime / organize_ground_floor / commission_contract.organize "
              "/ clinical_routes.bind_routes / commission_floor.compile_floor / clinical_routes.apply_routes",
        mode="Offline projection. Six anchor roles from frozen trips; no scripted room pairs or model scores.",
        id_map="one schedule row per room, add :01 to the original id",
        classifier="tools.clinical.TERMS only. Unresolved uses remain unknown.",
        unclassified_in_projection=sum(r["kind"] == "unknown" for r in problem["rooms"].values()),
        warning="Unknown kinds in the formal compiler default to staff destinations. "
                "Only the clinical delta is verified; no unrelated access permissions accepted.",
        prediction=brief["prediction"]["status"], groups=len(new["groups"]), anchors=len(new["gates"]),
        room_nodes=len(new["room_nodes"]), clinical_routes_bound=len(new["clinical_routes"]),
        rejected_as_office=rejected, prefer_reachable=len(extra), new_must=0, new_doors=0,
        clinical_witness=dict(control=old_access, suggestions=new_access, checked=len(extra),
                              uncovered_consultations=left,
                              note="Counts belong to the matched compiler projections, not to the source schedule."),
        published=False, geometry_checked=False)
    return dict(summary=summary, args=args | dict(clinical_routes=decisions),
                old_binding=old["binding"], new_binding=new["binding"],
                graph_sha256=[item["compile_receipt"]["graph_sha256"] for item in (first, second)]), summary
