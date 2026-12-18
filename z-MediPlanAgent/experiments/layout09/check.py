"""Independent compressed-cell audit of escaped cuts, room-edge exposure and shared contacts."""

from collections import defaultdict, deque
from itertools import combinations
from math import dist, pi
from statistics import median
from shapely import union_all, get_coordinates, contains_xy, box
import numpy as np
from experiments.layout08.measure import measure, rects
from tools.layout_units import service_project
from tools.layout_design import polygon


def contour(mass):
    coords = get_coordinates(mass)
    x, y = [np.unique(row) for row in coords.T]
    xc, yc = [(v[:-1] + v[1:]) * 0.5 for v in (x, y)]
    on = contains_xy(mass, xc[:, None], yc[None, :])
    area = np.diff(x)[:, None] * np.diff(y)[None, :]
    assert abs(float(area[on].sum()) - mass.area) < 1e-6
    # Flood from the outside on cells whose edges are exactly those of the constructed plan.
    seen = np.pad(on, 1, constant_values=False)
    q = deque([(0, 0)])
    seen[0, 0] = True
    while q:
        i, j = q.popleft()
        for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if 0 <= a < seen.shape[0] and 0 <= b < seen.shape[1] and not seen[a, b]:
                seen[a, b] = True
                q.append((a, b))
    internal = ~seen[1:-1, 1:-1]
    occupied = on | internal
    gap = np.zeros(on.shape) + np.inf
    for g, w, edges in [(occupied, gap, y), (occupied.T, gap.T, x)]:
        for row, widths in zip(g, w):
            hits = np.flatnonzero(row)
            for k in np.flatnonzero(np.diff(hits) > 1):
                a, b = hits[k] + 1, hits[k + 1]
                widths[a:b] = np.minimum(widths[a:b], edges[b] - edges[a])
    holes = float(area[internal].sum())
    convex = mass.convex_hull
    return {
        **{
            key: round(float(area[gap <= limit + 1e-7].sum()), 6)
            for key, limit in [("slit1", 1.2), ("slit4", 4), ("slit8", 8)]
        },
        "inside": round(holes, 6),
        "open": round(convex.area - mass.area - holes, 6),
        "hull_fill": round((mass.area + holes) / convex.area, 6),
        "excess": round(mass.exterior.length / convex.length - 1, 6),
        "compact": round(4 * pi * mass.area / mass.length**2, 6),
    }


def exposed(room, mass):
    # Does a 1.8 m facade bay face at least 6 m of uninterrupted air?
    a, b, c, d = room.bounds
    for start, end, j, sign, vertical in [
        (a, c, b, -1, False),
        (a, c, d, 1, False),
        (b, d, a, -1, True),
        (b, d, c, 1, True),
    ]:
        if end - start < 1.8:
            continue
        for u in np.linspace(start, end - 1.8, 7):
            v = u + 1.8
            ray = box(j, u, j + 6 * sign, v) if vertical else box(u, j, v, j + 6 * sign)
            if (mass & ray).area < 1e-7 and (mass.exterior & ray).length >= 1.8 - 1e-6:
                return True
    return False


def interfaces(r, shapes):
    classes = defaultdict(list)
    for row in r["topology"]["instances"]:
        label = row["group_id"]
        if row["node_id"].startswith("work_"):
            label = "support"
        if row["node_id"].startswith("landing"):
            label = "zone" + row["node_id"][7:]
        classes[label].append(shapes[row["id"]])
    zones = {k: union_all(g) for k, g in classes.items() if k != "arrival"}
    walls = {}
    for i, j in combinations(sorted(zones), 2):
        contact = (zones[i].boundary & zones[j].boundary).length
        if contact >= 1.8:
            walls[i + " / " + j] = round(contact, 4)
    return dict(
        seams=walls,
        shared=round(sum(walls.values()), 3),
        interface_ratio=round(2 * sum(walls.values()) / sum(v.length for v in zones.values()), 5),
    )


def audit(case, r):
    r = dict(r, units=service_project(case["project"], case["brief"])["waiting_units"])
    g = rects(r["floor"]["spaces"])
    mass = union_all(list(g.values()))
    clinics = [k["id"] for k in r["topology"]["instances"] if k["semantics"]["type"] == "consultation"]
    fronts = sum(exposed(g[k], mass) for k in clinics)
    m = measure(case, r)
    from shapely import Polygon

    fixed = union_all([polygon(t) for t in case["project"].get("fixed_objects", [])])
    hole = Polygon(mass.exterior) - mass
    return dict(
        **m,
        **contour(mass),
        **interfaces(r, g),
        clear6=fronts,
        fixed_inside=round(hole.intersection(fixed).area, 6),
        unassigned=round((hole - fixed).area, 6),
    )


def route_info(record, service, paths):
    types = {r["id"]: r["semantics"]["type"] for r in record["topology"]["instances"]}
    ratio = []
    for journey in service["records"]:
        legs = journey["legs"]
        minimum = sum(dist(t["points"][0], t["points"][-1]) for t in legs)
        ratio.append(journey["length_m"] / minimum)
    return dict(
        detour=round(median(ratio), 4),
        destinations={
            p["role"] + "/" + p["target"]: [
                p["length_m"],
                any(types[k] == "hall" for k in p["route"][1:-1]),
            ]
            for p in paths
        },
    )
