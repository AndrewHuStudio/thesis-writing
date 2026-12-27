"""Isolate the 80-room pharmacy interface using the ordered, registered inputs.

This is a conditional proof on a specific rigid candidate. None of its partial
solves or reference geometries are used in the floor search.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "experiments/codex-layout-independent-1226"))
from inventory import inputs
from replay import ACCEPTANCE, digest, source, save
from layout_engine.front_options import inventory
from layout_engine.coordination_graph import coordinate
from layout_engine.brief_grid import section_option
from layout_engine.port_compatibility import receiver_conflicts
from layout_engine.floor_check import assemble, passage_errors
from layout_engine.site import domain
from layout_engine.traffic_review import review
from layout_engine.post_grid import posts
from layout_engine.packing import Conflict

UNIT = "_dispense_0"
TRIANGLE = ["L12/BK_LOG", "L24/_dispense", "L25/RX02"]


def proof():
    base = ACCEPTANCE / "codex-cleanup-1226/08/registered/80.json"
    baseline = json.loads(base.read_bytes())
    assert digest(source(80)) == baseline["metadata"]["input_sha256"]
    study = baseline["study"]
    control = study["trials"][0]["control"]
    turn = 1
    solver = study["search"][0]["solver"]
    event = solver["events"][turn]
    q = event["position"]["partition"]["joint_macro"]
    assert q["status"] == "INFEASIBLE"
    seed = control["seed"] + turn
    assert q["seed"] == seed
    p, d = inputs(80)
    g, c, sizes = d["graph"], d["concept"], d["sizes"]
    rows = inventory(g, sizes, UNIT, control)
    assert [r["result"]["status"] for r in rows] == solver["locals"][UNIT]["status"]
    members = {k: v for k, v in g["nodes"].items() if v["group"] == UNIT or k in ("BK_LOG", "WRX")}
    links = [e for e in g["relations"] if e["a"] in members and (e["b"] in members or e["b"] == "@logistics")]
    subgraph = g | dict(nodes=members, relations=links)
    specs = {k: sizes[k] for k in members}
    problem = dict(layout_site=p["layout_site"])

    def section(m, r):
        section_option(m, r, g, sizes, c, turn)

    def trial(slot, *, drop=None, guided=True):
        graph = subgraph | dict(relations=[e for e in links if e["id"] != drop])
        return coordinate(problem, graph, specs, {UNIT: [rows[slot]]}, budget=.25, exact=True,
                          seed=seed, gate_anchor_tolerance=c["pitch"], compact_occupancy=True,
                          report_time=True, constrain=section if guided else None)

    old, = event["options"][UNIT]
    offered = [i for i, r in enumerate(rows) if r["result"]["status"] == "verified"]
    excluded = {i: issues for i in offered if (issues := receiver_conflicts(g, rows[i], sizes))}
    admitted = [i for i in offered if i not in excluded]
    new = admitted[turn % min(4, len(admitted))]
    output = dict(source=str(base.relative_to(ROOT)), input=baseline["metadata"], turn=turn, seed=seed,
                  control=control, members=members, sizes=specs, relations=links,
                  boundary_hash=digest(problem), measured_pitch=c["pitch"],
                  scope="Local CP only. Original buildable polygon and pharmacy. No other department, "
                        "full-floor mass budget, or independent floor approval. Deletions are diagnostic only.",
                  offered=offered, excluded=excluded, retained=admitted, old=old, new=new)
    tests = {i: trial(i) for i in offered}
    output["tests"] = {k: dict(status=r["status"], deterministic=r["deterministic"]) for k,r in tests.items()}
    output["old_local"] = rows[old]["result"]["plan"]
    output["old_all_ports"] = tests[old]
    output["old_without_section"] = trial(old, guided=False)
    output["single_omission"] = {k: trial(old, drop=k) for k in TRIANGLE}
    output["new_all_ports"] = chosen = tests[new]
    assert all(tests[i]["status"] == "INFEASIBLE" for i in excluded)
    assert output["old_without_section"]["status"] == "INFEASIBLE"
    assert all("state" in t for t in output["single_omission"].values())
    assert set(TRIANGLE) <= chosen["landing_intervals"].keys()
    print("Old slot",old,"conflicts",excluded,"replacement",new,flush=True)
    print("All required ports", output["tests"],flush=True)
    print("Diagnostic single omissions", {k:r["status"] for k,r in output["single_omission"].items()},flush=True)

    # Include original gross policy so the partial cannot pass as a whole floor.
    row = assemble(p, subgraph, specs, chosen, c["pitch"], seed)
    output["local_geometry"] = row
    print("Partial", row.get("errors"), flush=True)
    plan = row["plan"]
    widths = {k: specs[k]["short"] for k, v in members.items() if v["transit"]}
    rec = output["reference_grid"] = dict(seed=seed)
    try:
        plan.update(posts(plan | dict(_strip_widths=widths), c["pitch"], seed, None, rec))
        rec["passage_errors"] = passage_errors(plan, subgraph, specs)
    except Conflict as exc:
        rec["conflict"] = str(exc)
    site = dict(size=domain(p).bounds[2:], building=True, holes={}, columns=plan.get("columns", []))
    check = output["cut_review"] = review(subgraph, specs, site, plan)
    verified = {d["id"] for d in plan["doors"]} & set(check["verified"])
    assert set(TRIANGLE) <= verified
    assert ["RX01", "RX02"] not in check["access"]["patient"]
    assert ["RX01", "RX03"] not in check["access"]["staff"]
    print("Verified openings", sorted(verified), "review", check["errors"], flush=True)
    print("Reference grid", rec,flush=True)
    return output


if __name__ == "__main__":
    path = HERE / (sys.argv[1] + ".json")
    if path.exists():
        raise FileExistsError(path)
    save(path, proof())
