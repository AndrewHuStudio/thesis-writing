"""Node collinear faces before thickening. Extra skin projects outside the axis."""

from collections import defaultdict
from itertools import pairwise
from math import dist

from shapely import LineString, box, union_all
from shapely.geometry import mapping


def network(rooms, inner=0.16, outer=0.24):
    if not 0.06 <= inner <= outer <= 0.60:
        raise ValueError("Expected 0.06 <= internal <= external <= 0.60 m")
    faces = defaultdict(list)
    for r in rooms:
        b = r["box"]
        for a in (0, 1):
            for offset, sign in ((0, 1), (2, -1)):
                faces[a, b[1 - a + offset]].append((b[a], b[a + 2], sign, r))

    walls = []
    for (a, c), spans in sorted(faces.items()):
        ends = sorted({p for s in spans for p in s[:2]})
        for lo, hi in pairwise(ends):
            adjacent = [(side, r) for p, q, side, r in spans if p <= lo and hi <= q]
            if not adjacent:
                continue
            if len({s for s, _ in adjacent}) != len(adjacent):
                raise ValueError("Coincident faces on the same side")
            side = adjacent[0][0]
            ext = len(adjacent) == 1
            if ext:
                kind = "exterior"
            elif any(r["kind"] == "corridor" for _, r in adjacent):
                kind = "circulation"
            elif len({r["group"] for _, r in adjacent}) > 1:
                kind = "zone"
            else:
                kind = "partition"
            normal = [side, 0] if a else [0, side]
            axis = [[c, v] if a else [v, c] for v in (lo, hi)]
            thickness = outer if ext else inner
            walls.append(
                {
                    "id": f"W{len(walls) + 1:04}",
                    "kind": kind,
                    "axis": axis,
                    "normal": normal,
                    "spaces": [r["id"] for _, r in adjacent],
                    "thickness": thickness,
                    "inset": inner / 2,
                    "length": round(hi - lo, 7),
                }
            )
    return walls


def strip(w, segment):
    p, q = segment
    dx, dy = w["normal"]
    b = w["inset"]
    e = w["thickness"] - b
    corners = [(x + v * dx, y + v * dy) for x, y in (p, q) for v in (-e, b)]
    xx, yy = zip(*corners)
    return box(min(xx), min(yy), max(xx), max(yy))


def solids(walls, doors):
    lookup = {w["id"]: w for w in walls}
    bars = [strip(w, w["axis"]) for w in walls]
    # A pair of perpendicular exterior faces on one room leaves exactly one
    # outward quadrant empty. At a recess the two strips already overlap.
    for node in junctions(walls):
        if node["degree"] != 2:
            continue
        a, b = (lookup[k] for k in node["walls"])
        if len(a["spaces"]) != 1 or a["spaces"] != b["spaces"]:
            continue
        x, y = node["point"]
        dx, dy = (
            sum(n * (w["thickness"] - w["inset"]) for w, n in zip((a, b), axis))
            for axis in zip(a["normal"], b["normal"])
        )
        if dx and dy:
            bars.append(box(x, y, x - dx, y - dy))
    voids = []
    for d in doors:
        wall = lookup[d["wall_id"]]
        seg = d["segment"]
        host = LineString(wall["axis"])
        if dist(*seg) < 0.1 or not host.buffer(1e-7).covers(LineString(seg)):
            raise ValueError("Door not on host " + d["wall_id"])
        voids.append(strip(wall, seg))
    return mapping(union_all(bars, grid_size=1e-7).difference(union_all(voids, grid_size=1e-7)))


def junctions(walls):
    nodes = defaultdict(list)
    for w in walls:
        for p in w["axis"]:
            nodes[tuple(p)].append(w["id"])
    return [{"point": p, "walls": edges, "degree": len(edges)} for p, edges in nodes.items()]
