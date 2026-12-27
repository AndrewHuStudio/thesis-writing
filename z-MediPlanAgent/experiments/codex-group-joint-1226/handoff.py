"""Gate a proposed change before another registered turn. No historical target poses."""
from itertools import combinations
import json

from axis import load, save
from baseline import ROOT, inputs
from entrance import offer
from perimeter import proof
from joint import alternatives


def minimum_release(wall):
    base = sum(wall["all_17_minimum_dm"].values())
    def revised(ignore):
        active = [v["overhang_credit"] for k,v in wall["details"].items() if k not in ignore]
        return base+sum(sorted(active,reverse=True)[4:])
    for n in range(len(wall["details"])+1):
        rows = [(revised(removed),removed) for removed in combinations(sorted(wall["details"]),n)]
        feasible = [(v,k) for v,k in rows if v <= wall["max_perimeter_dm"]]
        if feasible:
            low,items = min(feasible)
            return dict(at_least=n, minimum_dm=low,example=items,bound_only=True)


if __name__=="__main__":
    part = load("joint")
    p,d = inputs(193)
    g = d["graph"]
    source = json.loads((ROOT/"recess/variants.json").read_bytes())
    regions = {r["id"]:r for r in part["contract"]["regions"]}
    affected,summary = [],{}
    for row in part["local"]:
        if row["region"] not in source:
            continue
        key,meta = row["region"],row["witness"]
        group,trial = regions[key],source[key]
        assert all(q["cp"]["seed"]==meta["seed"] for q in trial)
        assert sum(q["deterministic"] for q in trial) <= meta["budget"]+1e-6
        if key in ("region/24","region/25"):
            check = alternatives(p,g,d["sizes"],group,meta["topology"],meta["seed"],meta["budget"])
            assert all(t["cp"].get("boxes")==u["cp"].get("boxes") and
                       t["result"]["accepted"]==u["result"]["accepted"]
                       for t,u in zip(meta["candidates"],check,strict=True))
        first = trial[0]
        assert first["mode"]==2
        if first["result"]["accepted"]:
            affected.append(key)
        summary[key] = dict(status=first["cp"]["status"],errors=first["result"]["errors"],
                            accepted=first["result"]["accepted"],spent=sum(q["deterministic"] for q in trial))
        admitted = [offer(key,group["members"],g,q["cp"]["boxes"]) for q in trial if q["result"]["accepted"]]
        assert admitted
        row["offer"] = admitted[0]
        meta["candidates"] = trial
        part["port_compatibility"]["joint_slots"][key] = [r["ports"] for r in admitted]
        part["port_compatibility"]["domains"][key] = list(range(8*len(admitted)))
    wall = proof(d,part)
    report = dict(proposed=summary,work_setbacks=affected,wall=wall,
                  action="Reject this fixed combination" if wall["deficit_dm"] else "Further geometry required",
                  feedback=dict(owner="Topology + Layout",receiver="staff_node",change=minimum_release(wall),
                     hold="all 17 doors, commissioned staff entrance, waiting assignments, pitch and clearance",
                     return_to="joint work landing selection before independent regional folding",
                     scope="Necessary bound only. Release footprint choices, never remove required edges."))
    print(affected,wall["lower_bound_dm"],wall["max_perimeter_dm"],report["feedback"],flush=True)
    save("checkpoints/08.json",report)
