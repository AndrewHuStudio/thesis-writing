"""Bounded diagnostics of the two 193-room service regions, using their original slots."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cases import OUT, inputs, replay
from layout_engine.floor_concept import compile_mass, owner
from layout_engine import regional_portfolio as region
from layout_engine.coordination_graph import coordinate, rotations
from layout_engine.front_options import inventory


def setup(number):
    p, d = inputs(193)
    prior = json.loads((OUT / "05/new/193.json").read_bytes())
    ctl = prior["metadata"]["control"]
    g, sizes = d["graph"], d["sizes"]
    units = compile_mass(g, sizes, d["concept"])[2]
    singles = {k: v[0] for k, v in units.items() if len(v) == 1}
    search = prior["study"]["geometry_trial"]["search"]
    event = search["events"][0]
    part = event["position"]["partition"]
    group = next(q for q in part["contract"]["regions"] if q["id"] == f"region/{number}")
    item = next(q for q in part["local"] if q["region"] == group["id"])
    pool = {}
    for u in group["units"]:
        if u not in singles:
            rows = inventory(g, sizes, u, ctl)
            assert [r["result"]["status"] for r in rows] == search["locals"][u]["status"]
            pool[u] = [rows[j] for j in event["options"][u]]
    record = dict(source="05/new/193.json", input_hash=prior["metadata"]["input_sha256"],
                  graph_hash=replay.digest(g), turn=event["turn"], group=group,
                  options={k:event["options"][k] for k in pool}, control=ctl,
                  seed=item["witness"]["seed"], budget=part["local_budget"], before=item["status"],
                  offers={u:[dict(ports=r["ports"], boxes=r["result"]["plan"]["boxes"])
                             for r in items] for u,items in pool.items()})
    return record, g, sizes, group, pool, singles


def diagnose(number):
    rec, graph, sizes, group, pool, singles = setup(number)
    rows = rec["results"] = {}
    nodes = set(group["members"]) | set(group["receivers"])
    ports = [e for e in graph["relations"] if e["a"] in nodes and e["b"] in nodes and
             e["level"] == "must" and e["type"] in {"open", "door"} and
             owner(graph,e["a"]) != owner(graph,e["b"])]
    rec["contacts"] = ports
    rec["service"] = next(sizes[k]["service"] for k in group["members"] if k in singles.values())

    def test(name, omitted=(), mode="diagnostic"):
        def run(parcel, working, specs, offers, **kw):
            if mode == "relaxed":
                kw.update(constrain=None, pose_domains=None, compact_occupancy=False)
            elif mode == "diagnostic":
                kw.update(constrain=None)
            partial = working | dict(relations=[e for e in working["relations"] if e["id"] not in omitted])
            q = coordinate(parcel, partial, specs, offers, **kw)
            rows[name] = dict(omitted=list(omitted), mode=mode, result=q)
            # The local wrapper would reconstruct even omitted receiver contacts. Diagnostic
            # deletions never become offers, retain raw CP positions in this log only.
            return q if not omitted else {k:v for k,v in q.items() if k != "state"}
        with patch.object(region, "coordinate", run):
            region.local_portfolio(graph, sizes, group, pool, singles, seed=rec["seed"], budget=rec["budget"])
        q = rows[name]["result"]
        print(number, name, q["status"], round(q["deterministic"],5), flush=True)
        return q

    assert test("baseline", mode="actual")["status"] == rec["before"]
    test("all_free_rotations_no_merge_no_objective", mode="relaxed")
    # Paired department branches, work and staff access. Omit the public trunk
    # approach and the unrelated non-consultation third arm in the proof only.
    omit = [e["id"] for e in ports if "west" in (e["a"], e["b"]) or e["b"].endswith("_public_2")]
    assert len(ports)==7 and len(omit)==2
    core = [e["id"] for e in ports if e["id"] not in omit]
    if test("five_contacts",omit)["status"] == "INFEASIBLE":
        rec["sufficient"] = core
        for edge in core:
            test("drop_" + edge, [*omit,edge])
    else:
        for edge in ports:
            test("drop_" + edge["id"], [edge["id"]])
    return rec


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        path = HERE / ("region" + arg + ".json")
        if path.exists():
            raise FileExistsError(path)
        replay.save(path, diagnose(int(arg)))
