"""Independent room contact and publication checks. No solver input from prior runs."""

from contextlib import closing
import sqlite3, json, sys
from itertools import product
from shapely import box, union_all
from .bridge11b import (
    W,
    read,
    save,
    ORG,
    BRIEF,
    PROJECT,
    STUDY,
    FLOOR,
    nx,
    measure,
    public_network,
    failures,
)
from agents.scale_design import usage
from layout_engine.validation import fingerprint
from layout_engine.openings import common
from layout_engine.floor_concept import owner
from layout_engine.form_lines import spans
from layout_engine.contacts11b import pose, score
from layout_engine.traffic import OPENINGS
from layout_engine.joint_search import operations
from layout_engine.brief_grid import exterior


def history(k):
    file = W / k / "project.sqlite3"
    assert not file.with_name(file.name + "-wal").exists()
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("pragma quick_check").fetchone()[0] == "ok"
        return {
            (key, n): (json.loads(v), bool(obsolete))
            for key, n, v, obsolete in db.execute("select key,revision,value,stale from artifact_revisions")
        }


def verify(folder, n, source):
    h = history(folder)
    base = W / folder
    assert not any(key == FLOOR for key, j in h)
    s, stale = h[STUDY, n]
    assert not stale and s == read(base / f"study{n}.json")
    problem = source[BRIEF]["problem"]
    assert h[PROJECT, 1][0] == source[PROJECT] and h[BRIEF, 1][0] == source[BRIEF]
    saved = read(base / f"handoff{n}.json")
    assert saved["organization"] == h[ORG, n][0]
    org = h[ORG, n][0]["intent"]
    assert s["sources"] == {ORG: n, PROJECT: 1, BRIEF: 1} and s["intent"]["binding"] == org["binding"]
    assert fingerprint({k: v for k, v in org.items() if k != "binding"}) == org["binding"]
    d = saved["compiled"]
    assert [x["id"] for x in d["preference"]] == [
        x["id"] for x in source["allocation"]["review"] if x["action"] == "prefer"
    ]
    r = s["search"][0]["solver"]
    assert r["prefer"] == d["preference"] == org["ranked"]
    assert (
        r["compiled"]
        == d["graph"]
        == s["intent"]["graph"]
        == saved["organization"]["graph_preview"]["graph"]
    )
    assert r["geometry_input"] == s["intent"]["concept"] == d["concept"]
    trial = s["trials"][0]
    plan = trial["plan"]
    assert set(problem["rooms"]) <= set(plan["boxes"])
    check = measure(problem, s["intent"], plan)
    assert check == trial["check"] and not check["errors"] and len(check["legs"]) == 9
    assert not check["posts"]["door_hits"] and not check["enclosure"]["unassigned_m2"]
    assert usage(check, problem, source[BRIEF]) == trial["usage_scope"]
    op = operations(problem, d, plan, check)
    assert not op["issues"] and not op["entry"]["review"] and not exterior(problem, plan, d)["alerts"]
    assert not list(failures(d["concept"], plan, d["graph"]))
    net = public_network(d["graph"])
    real = nx.Graph()
    for e in plan["doors"]:
        if "patient" in e["roles"] and e["kind"] in ("door", "open") and e["a"] in net and e["b"] in net:
            real.add_edge(e["a"], e["b"], id=e["id"])
    assert {frozenset(e) for e in real.edges} == {
        frozenset(e) for e in org["building"]["structure"]["routes"]
    }
    if "court" in d["concept"]:
        y = plan["courts"][0]
        assert set(y["borders"]) == set(d["concept"]["court"]["fronts"]) and not y["accessible"]
        bad = plan | dict(doors=[e for e in plan["doors"] if {e["a"], e["b"]} != {"LINK", "WALK"}])
        assert list(failures(d["concept"], bad, d["graph"]))
        assert list(failures(d["concept"], plan | dict(courts=[]), d["graph"]))
    else:
        assert not plan["courts"]
    return dict(
        control=trial["control"],
        id=check["plan_id"],
        rooms=len(problem["rooms"]),
        usage=trial["usage_scope"],
        area=check["footprint"],
        public_net=round(sum(check["areas"][k] for k in net), 2),
        paths=list(nx.all_simple_paths(real, "MAIN", "CLIN")),
        openings=list(real.edges(data=True)),
        court=plan["courts"],
        seconds=trial["seconds"],
        clinical=s["clinical_review"],
        coarse=r["coarse"]["status"],
        rounds=[e["position"]["status"] for e in r["events"]],
        sources=s["sources"],
        binding=org["binding"],
        entry={e["b"]: e["point"] for e in plan["doors"] if e["kind"] == "interface"},
        actual_contact={
            x["id"]: bool(common(plan["boxes"][x["a"]], plan["boxes"][x["b"]])) for x in d["preference"]
        },
    )


def evidence(d, ev, z, cfg):
    """Independent geometric upper bounds for the one-turn frozen shell."""
    g = d["graph"]
    units = d["concept"]["form"]["units"]
    start = ev["position"]["boxes"]
    frozen = ev.get("neighbourhood", {}).get("fixed", [])
    final = z["boxes"]
    out = {}
    for e in cfg["edges"]:
        a, b = e["a"], e["b"]
        sides = [owner(g, t) for t in (a, b)]

        def group(t, boxes):
            return union_all([box(*boxes[n]) for n in units.get(t, [t])])

        def options(t, u):
            src = {k: start[k] for k in units.get(u, [u])}
            base = union_all([box(*rect) for rect in spans(src).values()])
            all_rows = {}
            for rotation in range(1 if len(src) == 1 or u in frozen else 8):
                cells = pose(src, rotation)
                current = union_all([box(*c) for c in cells.values()])
                if current.equals(base):
                    all_rows[fingerprint(cells)] = box(*cells[t])
            return list(all_rows.values())

        shapes = [options(t, u) for t, u in zip((a, b), sides)]
        assert sides[0] != sides[1]
        domain = [x.intersection(y).length for x, y in product(*shapes)]
        n = sum(l >= 18 for l in domain)
        if ev["contacts"].get("geometric_pairs"):
            assert n == ev["contacts"]["geometric_pairs"][e["id"]]
        gx, gy = [group(u, start) for u in sides]
        x, y = [box(*final[t]) for t in (a, b)]
        ax, ay = [group(u, final) for u in sides]
        out[e["id"]] = dict(
            endpoints=[a, b],
            units=sides,
            poses=list(map(len, shapes)),
            raw_shared=round(gx.intersection(gy).length, 3),
            raw_separation=round(gx.distance(gy), 3),
            raw_max_pair=max(domain) / 10,
            compatible=n,
            group_shared=round(ax.intersection(ay).length, 3),
            group_separation=round(ax.distance(ay), 3),
            separation=round(x.distance(y), 3),
            shared=round(x.intersection(y).length, 3),
            doors=[v["id"] for v in z["doors"] if {v["a"], v["b"]} == {a, b}],
            clinical=[
                v["id"] for v in g["relations"] if {v["a"], v["b"]} == {a, b} and v["level"] == "must"
            ],
        )
    return out


def trace(label, result):
    h = read(W / label / "handoff1.json")
    org = h["organization"]["intent"]
    s = read(W / label / "study1.json")
    d = h["compiled"]
    r = s["search"][0]["solver"]
    policy = r["contacts"]["policy"]
    assert policy["approved"] == fingerprint(d["preference"])
    assert policy["binding"] == result["binding"]
    which = {"O": "off", "E": "equal", "R": "rank"}[label[1]]
    assert policy["mode"] == which
    winners = policy["edges"]
    assert [e["weight"] for e in winners] == dict(off=[0] * 4, equal=[120] * 4, rank=[180, 170, 160, 150])[
        which
    ]
    assert [e["id"] for e in winners] == [e["id"] for e in org["review"] if e["action"] == "prefer"]
    assert [e["logit"] for e in winners] == [3.3874] * 4
    assert len(org["review"]) == 6 and len(r["events"]) <= result["control"]["rounds"]
    flow = []
    for ev in r["events"]:
        a = ev["contacts"]
        assert a["binding"] == policy["binding"]
        spent = ev["position"]["deterministic"] + ev.get("screened_out", {}).get("candidate", {}).get(
            "deterministic", 0
        )
        if a.get("budget") is not None:
            assert abs(a["budget"] - max(0, result["control"]["global"] - spent)) < 1e-6
            assert a["deterministic"] <= a["budget"] + 0.001
        flow.append(
            dict(
                turn=ev["turn"],
                phase=ev["stage"],
                cp=ev["position"]["status"],
                stop=a["status"],
                primary=spent,
                extra=a.get("deterministic", 0),
                left=a.get("budget"),
                payload=a,
            )
        )
    choice = r["contacts"]["choice"]
    z = s["trials"][0]["plan"]
    assert score(policy, z) == choice["after"] and choice["binding"] == policy["binding"]
    assert sorted(d["id"] for d in z["doors"]) == sorted(
        e["id"] for e in d["graph"]["relations"] if e["type"] in OPENINGS and e["level"] == "must"
    )
    ev = r["events"][-1]
    pairs = evidence(d, ev, z, policy)
    check = s["trials"][0]["check"]
    patient = nx.Graph(check["access"]["patient"])
    transit = {k for k, n in d["graph"]["nodes"].items() if n.get("transit")}
    for k, rec in pairs.items():
        a, b = rec["endpoints"]
        net = patient.subgraph(transit | {a, b})
        rec["patient_route"] = nx.shortest_path(net, a, b) if nx.has_path(net, a, b) else []
        rec["route_doors"] = []
        for u, v in zip(rec["patient_route"], rec["patient_route"][1:]):
            ids = [
                x["id"]
                for x in z["doors"]
                if {x["a"], x["b"]} == {u, v}
                and x["kind"] in ("door", "open")
                and "patient" in x["roles"]
                and x["id"] in check["verified"]
            ]
            assert ids
            rec["route_doors"].append(ids)
        assert abs(rec["shared"] * 10 - choice["after"]["detail"][k]["wall_dm"]) < 1e-4
        assert rec["doors"] == choice["after"]["detail"][k]["openings"]
    data = dict(
        policy=policy,
        inventory={u: len(opts) for u, opts in r["contacts"]["inventory"].items()},
        steps=flow,
        scores=choice,
        pairs=pairs,
    )
    result.update(data)
    assert d["concept"]["form"]["prior"] == fingerprint(d["preference"])
    # Exclude only the four coefficients and their derived digest from the fixed-input comparison.
    from copy import deepcopy

    stripped = deepcopy(d)
    for entry in stripped["preference"]:
        del entry["frontage_weight"]
    del stripped["concept"]["form"]["prior"]
    return dict(
        input=fingerprint(stripped),
        seed=fingerprint(result["control"]),
        prior=fingerprint(read(W / label / "topology.json")["receipts"][0]["data"]),
        offers=fingerprint([x["options"] for x in r["events"]]),
        placement=fingerprint(ev["position"]["boxes"]),
        coarse=fingerprint(r["coarse"]["boxes"]),
        build=fingerprint(z),
        hard=fingerprint(d["graph"]),
    )


def run(labels):
    f = read(W / "input.json")
    records = {}
    for k in labels:
        v = records[k] = verify(k, 1, f)
        v["digests"] = trace(k, v)
        print(k, v["id"][:20], v["seconds"], v["steps"][-1]["stop"], v["scores"]["after"]["value"])
    for letter in ("T", "C"):
        rows = [v["digests"] for k, v in records.items() if k[0] == letter]
        if rows:
            for key in ("input", "seed", "prior", "hard"):
                assert len({r[key] for r in rows}) == 1, key
    if "--record" in sys.argv:
        assert len(records) == 8
        for a, b in [("TE", "TE2"), ("TR", "TR2")]:
            assert records[a]["digests"] == records[b]["digests"]
            assert (
                read(W / a / "study1.json")["trials"][0]["plan"]
                == read(W / b / "study1.json")["trials"][0]["plan"]
            )
        save(W / "audit.json", records)
    return records


if __name__ == "__main__":
    run([k for k in sys.argv[1:] if not k.startswith("--")])
