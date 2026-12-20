"""Compare local access catchments and scale-free room packing, not pixel distances."""

from collections import Counter
from hashlib import sha256
import json

import networkx as nx
import numpy as np
from shapely import Polygon, STRtree

from tools.medigraph import DATASETS
from core.workspace import ROOT
from experiments.layout05_scale import write
from tools.layout07.units import PRIOR
from . import OUT


def neighborhood(shapes, types, rooms, links):
    graph = nx.Graph()
    graph.add_nodes_from(types)
    graph.add_edges_from(links)
    traffic = graph.subgraph(k for k, t in types.items() if t in ("hall", "corridor"))
    rooms = sorted(rooms)
    centers = {k: shapes[k].centroid.coords[0] for k in rooms}
    hands = []
    for host in sorted(traffic):
        served = sorted(set(graph[host]) & centers.keys())
        clinics = [k for k in served if types[k] == "consultation"]
        if len(served) < 3 and not clinics:
            continue

        def scatter(keys):
            if len(keys) < 3:
                return None
            minor, major = np.linalg.eigvalsh(np.cov([centers[k] for k in keys], rowvar=False))
            return round(float(np.sqrt(max(0, minor) / major)), 4) if major else None

        hands.append(
            dict(
                id=host,
                kind=types[host],
                n=len(served),
                clinics=len(clinics),
                functions=len({types[k] for k in served} - {"unknown"}),
                spread=scatter(served),
                clinic_spread=scatter(clinics),
                aspect=round(
                    Polygon(shapes[host].minimum_rotated_rectangle).length ** 2
                    / (16 * shapes[host].minimum_rotated_rectangle.area),
                    3,
                ),
            )
        )
    # Approximate physical contact only. Repeated with three drawing tolerances.
    deg = {}
    if rooms:
        polys = [shapes[k] for k in rooms]
        tree = STRtree(polys)
        for scale in (0.02, 0.05, 0.10):
            vals = []
            for p in polys:
                span = p.area**0.5
                border = p.boundary.buffer(span * scale, quad_segs=2)
                vals.append(
                    sum(
                        1
                        for j in tree.query(border)
                        if polys[j] is not p and (polys[j].boundary & border).length >= span * 0.4
                    )
                )
            deg[str(scale)] = [sum(x >= 3 for x in vals), len(vals)]
    consult = [k for k in rooms if types[k] == "consultation"]
    halls = [k for k in traffic if types[k] == "hall"]
    reach = nx.multi_source_dijkstra_path_length(traffic, halls) if halls else {}
    steps = [min([1 + reach[v] for v in graph[k] if v in reach], default=None) for k in consult]
    return dict(
        rooms=len(rooms),
        clinics=len(consult),
        halls=len(halls),
        junctions=sum(d >= 3 for _, d in traffic.degree),
        cycles=len(nx.cycle_basis(traffic)),
        near3=deg,
        hops=Counter("unlinked" if x is None else str(x) for x in steps),
        hosts=hands,
        nested=sum(
            not any(v in traffic for v in graph[k]) and any(v in centers for v in graph[k])
            for k in rooms
        ),
    )


def aggregate(data):
    hosts = [h for x in data for h in x["hosts"]]

    def quart(v):
        return [len(v), *np.round(np.percentile(v, [25, 50, 75]), 3).tolist()] if v else [0]

    return dict(
        drawings=len(data),
        rooms=sum(x["rooms"] for x in data),
        nested=sum(x["nested"] for x in data),
        clinics=sum(x["clinics"] for x in data),
        branching=sum(bool(x["junctions"]) for x in data),
        loops=sum(bool(x["cycles"]) for x in data),
        hops=sum((Counter(x["hops"]) for x in data), Counter()),
        near3={
            t: np.sum([x["near3"].get(t, [0, 0]) for x in data], axis=0).tolist()
            for t in ("0.02", "0.05", "0.1")
        },
        by_host={
            kind: dict(
                load=quart([h["clinics"] for h in hosts if h["kind"] == kind and h["clinics"]]),
                mixed=quart([h["functions"] for h in hosts if h["kind"] == kind and h["clinics"]]),
                spread=quart([h["spread"] for h in hosts if h["kind"] == kind and h["n"] >= 5]),
                clinic_spread=quart(
                    [h["clinic_spread"] for h in hosts if h["kind"] == kind and h["clinics"] >= 4]
                ),
            )
            for kind in ("hall", "corridor")
        },
    )


def survey():
    base = DATASETS
    manifest = (base / "manifest.json").read_bytes()
    samples = json.loads(manifest)["samples"]
    raw = (base / "access_review/direct_access.jsonl").read_bytes()
    assert sha256(raw).hexdigest() == PRIOR["access"]
    access = {x["sample_id"]: x for x in map(json.loads, raw.decode().splitlines())}
    rows = []
    for source in samples:
        key = source["sample_id"]
        for f in source["files"].values():
            assert sha256((ROOT.parent / f["path"]).read_bytes()).hexdigest() == f["sha256"]
        spaces = json.loads(
            (ROOT.parent / source["files"]["annotation"]["path"]).read_text("utf-8-sig")
        )["spaces"]
        types = {s["id"]: s["type"] for s in spaces}
        assert set(types) == set(access[key]["space_ids"])
        shapes = {s["id"]: Polygon(s["polygon_px"]) for s in spaces}
        rooms = {
            s["id"]
            for s in spaces
            if s["level"] == "room" and s["type"] not in ("hall", "corridor", "entrance")
        }
        rec = neighborhood(shapes, types, rooms, access[key]["access"])
        rows.append(
            dict(
                sample=key,
                category=source["sample_class"],
                floor=source["floor"],
                nodes=len(types),
                **rec,
            )
        )
    assert len(rows) == len(access) == 110
    sets = dict(
        all=rows,
        first=[r for r in rows if r["floor"] == "首层"],
        medium=[r for r in rows if 30 <= r["rooms"] <= 60],
        **{c: [r for r in rows if r["category"] == c] for c in "ABC"},
    )
    data = dict(
        manifest=sha256(manifest).hexdigest(),
        access=PRIOR["access"],
        rows=rows,
        cohorts={k: aggregate(v) for k, v in sets.items()},
    )
    OUT.mkdir(parents=True, exist_ok=True)
    write(OUT / "survey.json", data)
    print(data["cohorts"]["all"], data["cohorts"]["medium"])


if __name__ == "__main__":
    survey()
