"""Scale-free morphology of actual annotations. Coordinates are in image axes."""

from collections import Counter, defaultdict
from itertools import pairwise

import networkx as nx
import shapely as sh

from experiments.layout09.survey import close, margins

from .survey_access import PUBLIC


def shell(shapes, gardens, unit):
    mass = sh.union_all(list(shapes.values()))
    entries = {}
    for tolerance in (0.02, 0.05, 0.10):
        part = close(mass, tolerance * unit / 2)
        result = margins(part, unit)
        main = max(sh.get_parts(part), key=lambda p: p.area)
        voids = [sh.Polygon(ring) for ring in main.interiors]
        enclosed = Counter()
        for garden in gardens:
            g = sh.Polygon(garden["polygon_px"])
            if any(v.intersection(g).area >= 0.8 * g.area for v in voids):
                enclosed[garden["type"]] += 1
        # Count substantial lobes surviving the removal of narrow necks. This is a
        # morphological proxy, sensitive to the offset and unequal annotation coverage.
        lobes = {}
        for radius in (0.5, 1.0, 1.5):
            eroded = main.buffer(-radius * unit, join_style="mitre")
            lobes[str(radius)] = sum(v.area >= 2 * unit**2 for v in sh.get_parts(eroded))
        entries[str(tolerance)] = {
            **{k: round(v, 7) for k, v in result.items()},
            "enclosed_named": enclosed["courtyard"],
            "enclosed_landscape": enclosed["landscape"],
            "lobes": lobes,
        }
    return entries


def door_spans(relations, graph, shapes, types, rooms, unit):
    """Use actual door points on rectangular rooms, omitting ambiguous corners."""
    spans = []
    for relation in relations:
        if relation["type"] != "access":
            continue
        a, b = relation["source"], relation["target"]
        if not graph.has_edge(a, b):
            continue
        if types[a] in PUBLIC:
            a, b = b, a
        if a not in rooms or types[a] in PUBLIC or types[b] not in PUBLIC:
            continue
        poly = shapes[a]
        if poly.area < 0.88 * poly.envelope.area:
            continue
        x, y, u, v = poly.bounds
        for event in relation.get("openings", []):
            if event["kind"] != "door":
                continue
            p, q = event["position_px"]
            gaps = [abs(p - x), abs(q - y), abs(p - u), abs(q - v)]
            side = gaps.index(min(gaps))
            if gaps[side] > 0.10 * unit or sorted(gaps)[1] - gaps[side] < 0.02 * unit:
                continue
            point = sh.Point(p, q)
            if max(poly.boundary.distance(point), shapes[b].distance(point)) > 0.1 * unit:
                continue
            front, depth = (v - y, u - x) if side % 2 == 0 else (u - x, v - y)
            spans.append(
                {
                    "room": a,
                    "host": b,
                    "side": ["left", "top", "right", "bottom"][side],
                    "frontage_u": round(front / unit, 5),
                    "depth_u": round(depth / unit, 5),
                }
            )
    return spans


def runs(spans, shapes, unit):
    sides = defaultdict(set)
    for d in spans:
        sides[d["host"], d["side"]].add(d["room"])
    lengths = []
    for (_, side), ids in sides.items():
        i = ["left", "top", "right", "bottom"].index(side)
        k = 1 - i % 2
        rows = sorted((shapes[j].bounds[k], shapes[j].bounds[k + 2], shapes[j].bounds[i]) for j in ids)
        run = 1
        for (_, end, offset), (begin, _, other) in pairwise(rows):
            if max(abs(begin - end), abs(offset - other)) <= 0.10 * unit:
                run += 1
            else:
                lengths.append(run)
                run = 1
        lengths.append(run)
    return lengths


def contacts(shapes, unit):
    ids = list(shapes)
    geometries = list(shapes.values())
    tree = sh.STRtree(geometries)
    walls = []
    for i, shape in enumerate(geometries):
        edge = shape.boundary.buffer(0.05 * unit, quad_segs=2)
        for j in tree.query(edge):
            if i < j and (geometries[j].boundary & edge).length >= 0.4 * unit:
                walls.append((ids[i], ids[j]))
    return walls


def clusters(graph, shapes, zones, walls):
    """Group contiguous same-zone patches, retaining unrelated pieces separately."""
    related = nx.Graph()
    related.add_nodes_from(sorted(k for k in shapes if zones[k] not in {"unknown", "not_applicable"}))
    related.add_edges_from(
        (a, b)
        for a, b in [*walls, *graph.edges()]
        if a in related and b in related and zones[a] == zones[b]
    )
    parts = []
    first = {}
    domain = sh.union_all(list(shapes.values()))
    x, y, u, v = domain.bounds
    for component in nx.connected_components(related):
        group = sorted(component)
        shape = sh.union_all([shapes[k] for k in group])
        c = shape.centroid
        for k in group:
            first[k] = len(parts)
        parts.append(
            {
                "id": len(parts),
                "zone": zones[group[0]],
                "members": group,
                "xy": [round((c.x - x) / (u - x), 4), round((c.y - y) / (v - y), 4)],
                "area_share": round(shape.area / domain.area, 6),
            }
        )
    connections = Counter()
    for i, j in graph.edges():
        if i in first and j in first and first[i] != first[j]:
            connections[tuple(sorted([first[i], first[j]]))] += 1
    return parts, [[a, b, n] for (a, b), n in sorted(connections.items())]
