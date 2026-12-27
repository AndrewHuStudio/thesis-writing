"""Paired regional ablation using the original inventory, not a previous assignment."""
import json
import sys
from collections import Counter
from unittest.mock import patch

from cases import OUT, HERE, inputs, replay
from layout_engine.floor_concept import compile_mass
from layout_engine import regional_portfolio as region
from layout_engine.coordination_graph import coordinate
from layout_engine.front_options import inventory
from layout_engine.port_compatibility import compatibility
from layout_engine.boundaries import cavities
from layout_engine.metric_precision import box
from shapely import union_all


def paired(n, source, options):
    p,d = inputs(n)
    graph, sizes = d["graph"],d["sizes"]
    prior = json.loads((OUT/source/"new"/f"{n}.json").read_bytes())
    ctl = prior["metadata"]["control"]
    units = compile_mass(graph,sizes,d["concept"])[2]
    singles = {k:v[0] for k,v in units.items() if len(v)==1}
    search = prior["study"]["geometry_trial"]["search"]
    result = []
    generated = {}
    for event in search["events"]:
        part = event["position"]["partition"]
        contract = part["contract"]
        for item in part["local"]:
            group = next(q for q in contract["regions"] if q["id"] == item["region"])
            if "s6:01" not in group["members"]:
                continue
            pool = {}
            for u in group["units"]:
                if u not in singles:
                    if u not in generated:
                        generated[u] = inventory(graph, sizes, u, ctl)
                    pool[u] = [generated[u][j] for j in event["options"][u]]
            ports = {k:[r["ports"] for r in v] for k,v in pool.items()}
            print("input", event["turn"], ports, flush=True)
            record = dict(turn=event["turn"], region=group, ports=ports, options={k:event["options"][k] for k in pool},
                          seed=item["witness"]["seed"], budget=part["local_budget"], before=item["status"], results={})
            for method in options:
                def run(parcel, working, specs, offers, **kw):
                    # Force the original full domain and occupancy before the ablation.
                    kw.update(pose_domains=None, compact_occupancy=False)
                    if "sym" in method:
                        base = max(offers, key=lambda k:len(offers[k][0]["ports"]))
                        kw["pose_domains"] = {base:[8*i for i in range(len(offers[base]))]}
                    if "arc" in method:
                        kw["pose_pairs"] = compatibility(parcel,working,specs,offers)["pairs"]
                    if "feasible" in method:
                        kw["constrain"] = None
                    if "sat" in method:
                        kw["frontage_probe"] = True
                    if "merge" in method:
                        kw["compact_occupancy"] = True
                    return coordinate(parcel, working, specs, offers, **kw)
                with patch.object(region, "coordinate", run):
                    q = region.local_portfolio(graph, sizes, group, pool, singles,
                                               seed=record["seed"],budget=record["budget"])
                if q["offer"]:
                    placed = q["offer"]["result"]["plan"]["boxes"]
                    q["enclosed"] = [h.area for h in cavities(union_all([box(*a) for a in placed.values()]))]
                record["results"][method] = q
                print(method, q["status"], q.get("enclosed"), q["witness"].get("deterministic"), flush=True)
            result.append(record)
    return dict(scope="Regional CP only, no entrance anchors or whole-floor judgement.",
                input_hash=prior["metadata"]["input_sha256"], graph=replay.digest(graph), records=result)


if __name__ == "__main__":
    out = HERE/"macro"/(sys.argv[1]+".json")
    if out.exists():
        raise FileExistsError(out)
    replay.save(out,paired(193, "03", sys.argv[2:]))
