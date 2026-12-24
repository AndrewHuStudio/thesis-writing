"""Propose daylight courts only where an entire clear rectangle can be reserved."""

from itertools import combinations
from shapely import union_all, box
from .boundaries import cavities, enclosure


def assess(g, r):
    cells = {k: box(*v) for k, v in r["boxes"].items()}
    solid = union_all(list(cells.values()))
    yards = []
    for hole in cavities(solid):
        l, b, u, v = hole.bounds
        sides = sorted([u - l, v - b])
        if sides[0] < 7.6 - 1e-6 or sides[1] > 2.35 * sides[0] or hole.envelope.area - hole.area > 1e-5:
            continue
        edges = {k: round(c.boundary.intersection(hole.boundary).length, 3) for k, c in cells.items()}
        borders = {k: x for k, x in edges.items() if x >= 2.4}
        if not any(g["nodes"][k]["group"] == "public" for k in borders):
            continue
        yards.append(
            dict(outline=list(hole.exterior.coords), area=hole.area, borders=borders, accessible=False)
        )
    audit = enclosure(r | dict(courts=yards))
    return yards, audit


def feedback(g, r, audit):
    conflicts = []
    rects = r["state"]
    for a, b in combinations(rects, 2):
        for x, y in [(rects[a], rects[b]), (rects[b], rects[a])]:
            for i in (0, 1):
                delta = y[i] - x[i + 2]
                if not 0 < delta < 76:
                    continue
                j = 1 - i
                lo, hi = max(x[j], y[j]), min(x[j + 2], y[j + 2])
                if hi <= lo:
                    continue
                span = [x[i + 2], lo, y[i], hi] if not i else [lo, x[i + 2], hi, y[i]]
                gap = box(*(v / 10 for v in span))
                from shapely import Polygon

                if any(
                    gap.intersection(Polygon(d["outline"], d["holes"])).area > 1e-6
                    for d in audit["voids"]
                ):
                    conflicts.append((a, b, i))
    return conflicts
