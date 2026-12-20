"""Network statistics conditional on an observed access graph. Never infer metric scale."""

from collections import Counter, defaultdict
from statistics import median, quantiles
from hashlib import sha256
import json

import networkx as nx
from tools.medigraph import DATASETS
from core.workspace import ROOT
from experiments.layout07_prior import collect
from tools.layout07.units import PRIOR


def study():
    base = DATASETS
    manifest = json.loads((base / "manifest.json").read_text("utf8"))
    assert collect() == PRIOR
    raw = (base / "access_review/direct_access.jsonl").read_bytes()
    assert sha256(raw).hexdigest() == PRIOR["access"]
    access = {x["sample_id"]: x for x in map(json.loads, raw.decode().splitlines())}
    counts, totals = Counter(), Counter()
    roles = defaultdict(Counter)
    loads, hops, depths, independent = [], [], [], []
    rows = []
    for sample in manifest["samples"]:
        src = ROOT.parent / sample["files"]["annotation"]["path"]
        assert src.is_relative_to(ROOT.parent / "p-平面标注与数据处理/标注试样")
        types = {x["id"]: x["type"] for x in json.loads(src.read_text("utf-8-sig"))["spaces"]}
        g = nx.Graph()
        g.add_nodes_from(types)
        g.add_edges_from(access[sample["sample_id"]]["access"])
        halls = [a for a, t in types.items() if t == "hall"]
        corridors = [a for a, t in types.items() if t == "corridor"]
        clinics = [a for a, t in types.items() if t == "consultation"]
        doors = [a for a, t in types.items() if t == "entrance"]
        pub = g.subgraph(halls + corridors)
        entry = g.subgraph(halls + corridors + doors)
        reach = nx.multi_source_dijkstra_path_length(entry, doors) if doors else {}
        near = nx.multi_source_dijkstra_path_length(pub, halls) if halls else {}
        ratios = []
        for a in halls + corridors:
            adj = Counter(types[k] for k in g[a])
            if adj["consultation"] and types[a] == "corridor":
                loads.append(adj["consultation"])
                ratios.append(adj["consultation"])
            if types[a] == "corridor" and adj["consultation"] and adj["staff_support"]:
                counts["same_staff_clinic"] += 1
            for t in adj:
                roles[t][types[a]] += 1
            totals[types[a]] += 1
        for a in clinics:
            distances = [near[b] + 1 for b in g[a] if b in near]
            if distances:
                hops.append(min(distances))
            d = [reach[b] + 1 for b in g[a] if b in reach]
            if d:
                depths.append(min(d))
        if doors and clinics:
            accessible = g.subgraph(corridors + doors)
            without = set(nx.multi_source_dijkstra_path_length(accessible, doors))
            independent.append(sum(bool(set(g[k]) & without) for k in clinics) / len(clinics))
        counts["multi_entry"] += int(len(doors) > 1)
        counts["distinct_halls"] += int(len(halls) > 1)
        counts["multi_court"] += int(list(types.values()).count("courtyard") > 1)
        counts["with_clinics"] += int(bool(clinics))
        rows.append([sample["sample_id"], len(g), len(doors), len(halls), len(clinics), len(ratios)])

    def stats(v):
        return dict(
            n=len(v), q=[round(x, 3) for x in quantiles(v, n=4, method="inclusive")], median=median(v)
        )

    return dict(
        source=PRIOR,
        counts=counts,
        corridors=totals,
        hosts=roles,
        clinics_on_corridor=stats(loads),
        hops_to_hall=stats(hops),
        hops_to_exit=stats(depths),
        bypass_fraction=stats(independent),
        drawings=rows,
    )


if __name__ == "__main__":
    from . import ROOT as OUT
    from experiments.layout05_scale import write

    data = study()
    write(OUT / "survey.json", data)
    print({k: v for k, v in data.items() if k not in ("drawings", "hosts", "source")})
    print(data["hosts"])
