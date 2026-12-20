"""Rebuild only aggregate proposal statistics. No individual plans in production."""

from collections import Counter
from hashlib import sha256
import json
from statistics import median

import networkx as nx
from shapely import Polygon
from tools.medigraph import DATASETS
from core.workspace import ROOT
from tools.layout_geometry.audit import fingerprint


def collect():
    dataset = DATASETS

    def read(file):
        return json.loads(file.read_text(encoding="utf-8-sig"))

    manifest = read(dataset / "manifest.json")
    graph_file = dataset / "access_review/direct_access.jsonl"
    graphs = {
        r["sample_id"]: r for r in map(json.loads, graph_file.read_text(encoding="utf8").splitlines())
    }
    assert (
        sha256(graph_file.read_bytes()).hexdigest()
        == read(dataset / "splits.json")["assets_sha256"]["access_review/direct_access.jsonl"]
    )
    counts = Counter()
    ratios = []
    hall_loads = []
    for record in manifest["samples"]:
        for ref in record["files"].values():
            assert sha256((ROOT.parent / ref["path"]).read_bytes()).hexdigest() == ref["sha256"]
        src = read(ROOT.parent / record["files"]["annotation"]["path"])
        rows = {r["id"]: r for r in src["spaces"]}
        links = graphs[record["sample_id"]]
        assert set(rows) == set(links["space_ids"])
        g = nx.Graph()
        g.add_nodes_from(rows)
        g.add_edges_from(links["access"])
        types = {k: r["type"] for k, r in rows.items()}
        public = g.subgraph(k for k, t in types.items() if t in ("hall", "corridor"))
        counts["drawings"] += 1
        counts["nodes"] += len(g)
        counts["branch"] += int(any(d >= 3 for _, d in public.degree()))
        counts["loop"] += int(bool(nx.cycle_basis(public)))
        counts["court"] += int("courtyard" in types.values())
        for k, r in rows.items():
            if types[k] == "hall":
                n = sum(types[i] == "consultation" for i in g[k])
                if n:
                    hall_loads.append(n)
            if types[k] == "consultation":
                counts["clinics"] += 1
                nn = {types[v] for v in g[k]}
                for t in ("hall", "corridor"):
                    counts[t] += int(t in nn)
                counts["both"] += int({"hall", "corridor"} <= nn)
                if r["level"] == "room":
                    p = Polygon(r["polygon_px"]).minimum_rotated_rectangle
                    a, b, c = list(p.exterior.coords)[:3]
                    from math import dist

                    u, v = sorted([dist(a, b), dist(b, c)])
                    ratios.append(v / u)
    return dict(
        source=fingerprint(manifest),
        access=sha256(graph_file.read_bytes()).hexdigest(),
        counts=dict(counts),
        clinic_aspect=round(median(ratios), 4),
        per_hall=median(hall_loads),
        room_count=len(ratios),
    )


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=2))
