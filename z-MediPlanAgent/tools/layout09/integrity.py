"""Distinguish enclosed holes, unbuilt convex bays, and opposed exterior walls."""

from collections import defaultdict
from itertools import pairwise
from math import pi
from shapely import Polygon, box, union_all, get_parts


def opposed(shape):
    # Sweep the exterior ring only. Inner rings never count as exterior grooves.
    coords = list(shape.exterior.coords)
    out = []
    for axis in (0, 1):
        crossings = defaultdict(list)
        for p, q in pairwise(coords):
            if p[axis] == q[axis]:
                continue
            if p[1 - axis] != q[1 - axis]:
                raise ValueError("Opposed-wall sweep requires an orthogonal outline")
            for x in (p[axis], q[axis]):
                crossings[x].append(p[1 - axis])
        active = set()
        runs = {}
        for a, b in pairwise(sorted(crossings)):
            for y in crossings[a]:
                active.symmetric_difference_update({y})
            ys = sorted(active)
            assert len(ys) % 2 == 0
            for c, d in zip(ys[1::2], ys[2::2]):
                runs[c, d] = runs.get((c, d), []) + [(a, b)]
        for (c, d), intervals in runs.items():
            spans = []
            for a, b in intervals:
                if spans and a == spans[-1][1]:
                    spans[-1] = (spans[-1][0], b)
                else:
                    spans.append((a, b))
            for a, b in spans:
                bounds = (a, c, b, d) if not axis else (c, a, d, b)
                out.append((d - c, b - a, bounds))
    return out


def slots(shape, width):
    shapes = [box(*bounds) for gap, _, bounds in opposed(shape) if gap <= width + 1e-7]
    return list(get_parts(union_all(shapes))) if shapes else []


def envelope(mass):
    full = Polygon(mass.exterior)
    hull = full.convex_hull
    recess = hull.area - full.area
    data = opposed(full)
    result = dict(
        area=mass.area,
        inside=full.area - mass.area,
        open=recess,
        perimeter=mass.length,
        hull_fill=full.area / hull.area,
        compact=4 * pi * mass.area / mass.length**2,
        excess=full.length / hull.length - 1,
        box_fill=mass.area / full.envelope.area,
        setback_fraction=recess / hull.area,
        deepest=max((d for g, d, _ in data if g <= 8.000001), default=0),
        steps=sum(
            0 < abs(x - u) + abs(y - v) < 0.6
            for (x, y), (u, v) in pairwise(full.simplify(0).exterior.coords)
        ),
    )
    for k, limit in [("slit1", 1.2), ("slit4", 4), ("slit8", 8)]:
        rects = [box(*b) for gap, d, b in data if gap <= limit + 1e-7]
        result[k] = union_all(rects).area if rects else 0
    return {k: round(float(v), 6) for k, v in result.items()}
