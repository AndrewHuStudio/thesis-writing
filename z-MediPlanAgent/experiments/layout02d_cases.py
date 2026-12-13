"""Measure two shared distribution spaces in the reviewed sample graphs, without training."""
from collections import defaultdict
import json
from pathlib import Path
import sys

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.workspace import ROOT
from experiments.layout_evidence import DATA, read, save


def pairs(graph, kinds):
    groups = defaultdict(list)
    for k in sorted(graph):
        if kinds[k] in ("hall", "corridor", "entrance") or graph.degree[k] != 2:
            continue
        a, b = sorted(graph[k])
        if {kinds[a], kinds[b]} <= {"hall", "corridor"}:
            groups[(a, b)].append(k)
    return [dict(distributors=[a, b], types=[kinds[a], kinds[b]], members=v,
                 consult=sum(kinds[k] == "consultation" for k in v))
            for (a, b), v in groups.items()]


def main(root):
    reviewed = {v["sample_id"]: v for v in map(json.loads, (DATA/"access_review/direct_access.jsonl")
                                                .read_text(encoding="utf-8").splitlines())}
    results = []
    for sample in read(DATA/"manifest.json")["samples"]:
        key = sample["sample_id"]
        data = read(ROOT.parent/sample["files"]["annotation"]["path"])
        kinds = {s["id"]: s["type"] for s in data["spaces"]}
        graph = nx.Graph()
        graph.add_nodes_from(reviewed[key]["space_ids"])
        graph.add_edges_from(reviewed[key]["access"])
        results.append(dict(sample=key, name=sample["project"], n=len(kinds), grade=sample["sample_class"],
                            groups=pairs(graph, kinds)))
    stats = {}
    for name, items in (("all", results), ("C_15_25", [q for q in results if q["grade"] == "C"
                                                      and 15 <= q["n"] <= 25])):
        stats[name] = dict(sheets=len(items), **{f"size_{n}_consult_{k}": [
            q["sample"] for q in items if any(len(g["members"]) >= n and g["consult"] >= k
                                               for g in q["groups"])] for n, k in [(2, 0), (2, 2), (5, 3)]})
    save(root/"interfaces.json", dict(stats=stats, cases=results))
    print(stats)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
