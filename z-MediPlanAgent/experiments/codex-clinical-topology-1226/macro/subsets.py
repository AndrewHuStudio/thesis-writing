"""Exhaustive shape tuples for the identified five contacts only, all eight poses live."""
from itertools import product
import json
from regions import HERE, inputs, coordinate, compile_mass, region, owner, replay, patch


def proof(number):
    rec = json.loads((HERE / f"region{number}.json").read_bytes())
    p, d = inputs(193)
    g, sizes = d["graph"], d["sizes"]
    assert rec["graph_hash"] == replay.digest(g)
    units = compile_mass(g, sizes, d["concept"])[2]
    singles = {u: ids[0] for u, ids in units.items() if len(ids) == 1}
    group = rec["group"]
    active = [edge for edge in rec["contacts"] if edge["id"] in rec["sufficient"]]
    endpoints = {k for edge in active for k in (edge["a"], edge["b"])}
    involved = {owner(g, k) for k in endpoints}
    keys = [u for u in rec["offers"] if u in involved]
    reduced = {k for k in g["nodes"] if owner(g,k) in involved}
    assert len(keys) == 3
    output = dict(scope="Five contacts only. All rigid rotations and reflections. No merged "
                        "cells, pinning or optimization. Slots use measured offers from regions.py.",
                  graph_hash=rec["graph_hash"], input_hash=rec["input_hash"], contacts=active,
                  keys=keys, members=sorted(reduced), seed=rec["seed"], budget=rec["budget"], trials=[])
    # Internal member positions are already fixed in each verified local offer.
    pool = {k: [dict(graph=dict(relations=[]), ports=row["ports"],
                     result=dict(status="verified",plan=dict(boxes=row["boxes"]))) for row in offers]
            for k, offers in rec["offers"].items()}

    def run(parcel, working, specs, offers, **kw):
        nodes = {k:v for k,v in working["nodes"].items() if k in reduced}
        slim = working | dict(nodes=nodes, relations=active)
        for choice in product(*(range(len(offers[k])) for k in keys)):
            subset = {k: [offers[k][i]] for k,i in zip(keys, choice)}
            slots = {k:rec["options"][k][i] for k,i in zip(keys,choice)}
            q = coordinate(parcel, slim, specs, subset, exact=True, budget=kw["budget"],
                           seed=kw["seed"], report_time=True, compact_occupancy=False)
            print(number, slots, q["status"], round(q["deterministic"],6),flush=True)
            output["trials"].append(dict(slots=slots, witness=q))
        return dict(status="diagnostics_only")

    with patch.object(region, "coordinate", run):
        region.local_portfolio(g, sizes, group, pool, singles, seed=rec["seed"], budget=rec["budget"])
    output["all_rejected"] = all(row["witness"]["status"] == "INFEASIBLE" for row in output["trials"])
    return output


if __name__ == "__main__":
    for n in (24, 25):
        result = HERE / f"subset{n}.json"
        if result.exists():
            raise FileExistsError(result)
        replay.save(result, proof(n))
