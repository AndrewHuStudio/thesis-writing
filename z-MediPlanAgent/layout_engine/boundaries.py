"""Axis outlines, wall occupation and suspected unassigned space in metres."""

from itertools import combinations

from shapely import Point, Polygon, get_parts, set_precision, union_all
from .metric_precision import box

from .openings import common

EXTERIOR = 0.16
INTERIOR = 0.10
# A diagnostic opening width, not a building regulation.
THROAT = 1.20


def cavities(shape):
    for part in get_parts(shape):
        if isinstance(part, Polygon):
            yield from (Polygon(ring) for ring in part.interiors)


def recesses(axes, plan, reservation):
    """Inspect wider openings up to one reference bay. Keep the mouth, not just its throat."""
    entrances = [Point(d["point"]) for d in plan.get("doors", []) if d["kind"] == "entry"]
    pitch = plan.get("pitch", 7.5)
    marks = [THROAT, pitch / 2, pitch]
    suspected = []
    reviewed = []
    for span in marks:
        closed = axes.buffer(span / 2, join_style="mitre").buffer(-span / 2, join_style="mitre")
        filled = set_precision(union_all([closed, *cavities(closed)]), 0.0001)
        for pocket in get_parts(filled.difference(axes)):
            if pocket.area < 0.001:
                continue
            mouth = pocket.boundary.difference(axes.boundary).length
            served = any(pocket.distance(p) < 0.001 for p in entrances)
            if served or pocket.intersection(reservation).area > 0:
                reason = "entry" if served else "court"
            elif span == THROAT or pocket.area >= 1.5 * mouth**2:
                suspected.append(pocket)
                continue
            else:
                reason = "shallow"
            item = {
                "bounds": list(pocket.bounds),
                "area_m2": round(pocket.area, 3),
                "mouth_m": round(mouth, 3),
                "condition": reason,
            }
            if item not in reviewed:
                reviewed.append(item)
    return union_all(suspected), reviewed


def enclosure(plan):
    rects = plan["boxes"]
    cells = {k: box(*v) for k, v in rects.items()}
    axes = union_all(list(cells.values()))
    reservation = box(*plan["court"]) if plan.get("court") else Polygon()
    if plan.get("courts"):
        reservation = union_all([Polygon(c["outline"]) for c in plan["courts"]])
    walls = axes.buffer(EXTERIOR, join_style="mitre")
    residual, reviewed = recesses(axes, plan, reservation)
    gaps = []
    for region in get_parts(residual):
        if region.area < 0.0001:
            continue
        keys = sorted(
            k for k, cell in cells.items() if cell.boundary.intersection(region.boundary).length > 0.001
        )
        gaps.append(
            {
                "spaces": keys,
                "axis_m2": round(region.area, 4),
                "bounds": list(region.bounds),
                "outline": [list(pt) for pt in region.exterior.coords],
                "holes": [[list(pt) for pt in r.coords] for r in region.interiors],
            }
        )
    steps = []
    shared = 0
    contacts = []
    for a, b in combinations(sorted(cells), 2):
        wall = common(rects[a], rects[b])
        if not wall:
            continue
        dim, _, lo, hi = wall
        length = hi - lo
        for d in [1 - dim, 3 - dim]:
            diff = round(abs(rects[a][d] - rects[b][d]), 4)
            if 0 < diff < 0.6:
                steps.append({"pair": [a, b], "edge": d, "offset_m": diff})
        shared += length
        contacts.append([a, b, round(length, 3)])
    return {
        "axis_holes": sum(1 for hole in cavities(axes) if hole.difference(reservation).area > 1e-4),
        "wall_cavities_m2": sorted(
            round(g.area, 4) for g in cavities(walls) if g.difference(reservation).area > 1e-4
        ),
        "unassigned_m2": round(residual.area, 4),
        "other_recesses": reviewed,
        "voids": sorted(gaps, key=lambda r: -r["axis_m2"]),
        "short_steps": steps,
        "shared_m": round(shared, 3),
        "shared": contacts,
        "facade_m": round(axes.length, 3),
        "axis_m2": round(axes.area, 3),
        "shell_m2": round(walls.area, 3),
    }


def column_audit(plan):
    hits = []
    for x, y in plan["columns"]:
        for d in plan["doors"]:
            i = d["axis"]
            if (
                abs(d["point"][i] - (x, y)[i]) < 0.65
                and abs(d["point"][1 - i] - (x, y)[1 - i]) < d["width"] / 2 + 0.26
            ):
                hits.append([d["a"], d["b"], x, y])
    walls = union_all([box(*r).boundary for r in plan["boxes"].values()])
    return {
        "door_hits": hits,
        "free_posts": sum(walls.distance(Point(p)) > 0.18 for p in plan["columns"]),
        "count": len(plan["columns"]),
    }
