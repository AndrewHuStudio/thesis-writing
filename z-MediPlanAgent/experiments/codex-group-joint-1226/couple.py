"""Do both measured portions fit the SAME staff and west hosts? No gate substitutions."""
import json
import sys

from baseline import inputs, replay, ROOT, save
from joint import site_guard, subgraph, coordinate, structural_limits, measure
from entrance import offer, review_local
from axis import load


def simultaneous(label, arm=None):
    p, d = inputs(193)
    g = d["graph"]
    pitch = d["concept"]["pitch"]
    records = [json.loads((ROOT/f"shape7/{i}.json").read_bytes()) for i in (24,25)]
    if arm:
        slots = {r["region"]:r["witness"] for r in load(arm)["local"]}
        for item in records:
            item["candidates"] = slots[item["region"]["id"]]["candidates"]
    grouping = {}
    hosts = {e["a"] for e in g["relations"] if e["type"]=="interface"}
    arms = {}
    for rec in records:
        assert rec["graph"] == replay.digest(g)
        r = rec["region"]
        grouping.update(dict.fromkeys(r["members"],r["id"]))
        arms[r["id"]] = [offer(r["id"],r["members"],g,q["cp"]["boxes"]) for q in rec["candidates"]
                         if q["result"]["accepted"]]
        assert set(r["receivers"]) == {"west","staff_node"}
    out = {}
    for stage,extra in (("pair",set()),("lobby",{"hall"}),("gates",hosts)):
        gates = stage == "gates"
        keys = set(grouping) | {"west","staff_node"} | extra
        local = subgraph(g,keys,gates=gates)
        work = local | dict(nodes={k:v | dict(group=grouping[k]) if k in grouping else v
                                  for k,v in local["nodes"].items()})
        sizes = {k:d["sizes"][k] for k in keys}
        def guard(m,r):
            structural_limits(m,r,d["concept"])
            site_guard(m, {k:v for k,v in r.items() if k not in arms},g,sizes,pitch)
        q = coordinate(p,work,sizes,arms,budget=1.1 if gates else records[0]["budget"], seed=17,
                       exact=True,report_time=True,compact_occupancy=True,constrain=guard,
                       gate_anchor_tolerance=pitch if gates else None)
        trial = out[stage] = dict(keys=sorted(keys),cp=q,
            links=[e["id"] for e in local["relations"] if e["a"] in extra | {"west","staff_node"}])
        if "state" in q and not gates:
            trial["detail"] = measure(p,local,sizes,q,pitch,17,max(.001,records[0]["budget"]-q["deterministic"]))
        if "state" in q and gates:
            trial["detail"] = []
            for item in records:
                h = item["motif"]
                from probe import walks
                from layout_engine.floor_check import assemble
                if "assembly" not in trial:
                    trial["assembly"] = assemble(p,local,sizes,q | dict(gate_anchor_tolerance=pitch),pitch,17)
                assembly = trial["assembly"]
                if "plan" in assembly:
                    from layout_engine.traffic_review import review
                    from layout_engine.site import domain
                    plan = assembly["plan"]
                    check = review(local,sizes,dict(size=domain(p).bounds[2:],building=True,holes={},
                                   columns=plan.get("columns",[])),plan)
                    trial["review"] = check
                    trial["detail"].append(walks(dict(graph=local,rooms=[h["wait"],h["office"],*h["clinics"]]),plan,check))
        print(stage,q["status"],q["deterministic"],q.get("state"),str(trial.get("assembly",{}).get("errors")),flush=True)
    save(f"{label}/shared.json",out)


if __name__ == "__main__":
    simultaneous(*sys.argv[1:])
