"""Measure the realised grid and physical columns. Dimensions are in metres."""

from collections import Counter, defaultdict
from itertools import pairwise
from math import isfinite
from statistics import mean, median

import numpy as np
import shapely as sh
from shapely.geometry import shape

from tools.layout_geometry.shapes import AREA_EPS_M2 as AREA
from tools.layout_geometry.shapes import LENGTH_EPS_M as EPS


def axis(values):
    if any(type(x) not in (int, float) or not isfinite(x) for x in values):
        raise ValueError("non-finite grid coordinate")
    ordered = sorted(values)
    if any(b - a <= EPS for a, b in pairwise(ordered)):
        raise ValueError("duplicate grid coordinate")
    return ordered


def spacing(values):
    bays = [b - a for a, b in pairwise(values)]
    if not bays:
        return None, None
    module = median(bays)
    return round(module, 6), round(mean(abs(x - module) for x in bays), 6)


def geometry(plan, mass, issues):
    grid = plan.get("grid", {"mode": "free", "columns": [], "x": [], "y": []})
    mode = grid["mode"]
    x, y = (axis(grid.get(k, [])) for k in ("x", "y"))
    rows = grid.get("columns", [])
    if mode not in {"free", "fixed", "joint"}:
        raise ValueError("unknown grid mode")
    if bool(rows) != (mode != "free"):
        issues.append("column_count:" + mode)
    if not isinstance(rows, list) or len(x) * len(y) > 100000:
        raise ValueError("invalid grid extent")
    wall = next(w for w in plan["walls"] if len(w["spaces"]) == 1)
    envelope = mass.buffer(wall["thickness"] - wall["inset"], join_style="mitre")
    points = {}
    boxes = []
    labels = []
    errors = []
    for row in rows:
        key = row["id"]
        if not isinstance(key, str) or not key or key in labels:
            raise ValueError("duplicate or empty column ID")
        a, b, c, d = row["box"]
        if not all(type(v) in (float, int) and isfinite(v) for v in [a, b, c, d]) or a >= c or b >= d:
            raise ValueError("invalid column box " + key)
        if abs(c - a - 0.32) > EPS or abs(d - b - 0.32) > EPS:
            issues.append("column_size:" + key)
        column = sh.box(a, b, c, d)
        if (column - envelope).area > AREA:
            issues.append("column_outside:" + key)
        u, v = (a + c) / 2, (b + d) / 2
        if not x or not y:
            raise ValueError("missing grid axes")
        i = min(range(len(x)), key=lambda i: abs(x[i] - u))
        j = min(range(len(y)), key=lambda j: abs(y[j] - v))
        delta = max(abs(x[i] - u), abs(y[j] - v))
        errors.append(delta)
        if delta > EPS:
            issues.append("column_axis:" + key)
        else:
            points[i, j] = key
        boxes.append(column)
        labels.append(key)
    tree = sh.STRtree(boxes)
    for i, j in zip(*tree.query(np.asarray(boxes, dtype=object))):
        if i < j and (boxes[i] & boxes[j]).area > AREA:
            issues.append("column_overlap:" + labels[i] + "/" + labels[j])
    values = {
        "grid_mode": mode,
        "columns": len(rows),
        "column_max_error_m": round(max(errors), 7) if errors else None,
    }
    for k, vals in [("x", x), ("y", y)]:
        module, error = spacing(vals)
        values["grid_" + k + "_median_m"] = module
        values["grid_" + k + "_deviation_m"] = error
    values.update(continuity(mass, x, y, set(points)))
    values.update(spans(mass, x, y, points))
    return values, labels, boxes, tree


def continuity(mass, x, y, points):
    """A bay is eligible only if its two interior intersections and entire segment lie in the mass."""
    sh.prepare(mass)
    eligible = set()
    if x and y:
        inside = sh.contains_xy(mass, np.asarray(x)[:, None], np.asarray(y)[None, :])
        eligible = {tuple(v) for v in np.argwhere(inside).tolist()}
    bays = []
    for i, j in sorted(eligible):
        for u, v in ((i + 1, j), (i, j + 1)):
            if (u, v) in eligible:
                bays.append(((i, j), (u, v)))
    candidates = installed = 0
    if bays:
        lines = sh.linestrings([[(x[i], y[j]), (x[u], y[v])] for (i, j), (u, v) in bays])
        for (a, b), ok in zip(bays, sh.covers(mass, lines), strict=True):
            if ok:
                candidates += 1
                installed += int(a in points and b in points)
    return {
        "grid_inside": len(eligible),
        "grid_missing": len(eligible - points),
        "grid_coverage": round(len(points & eligible) / len(eligible), 6) if eligible else None,
        "grid_bays": candidates,
        "grid_linked": installed,
        "grid_continuity": round(installed / candidates, 6) if candidates else None,
    }


def physical(plan, labels, boxes, tree, issues):
    """Check openings through wall thickness, door leaves, tracks and actual furniture."""
    checks = []
    for item in plan["furniture"]:
        checks.append(("furniture", item["room_id"] + "/" + item["kind"], sh.box(*item["box"])))
    walls = {w["id"]: w for w in plan["walls"]}
    for d in plan["doors"]:
        key = d["id"]
        wall = walls[d["wall_id"]]
        lo = wall["inset"] - wall["thickness"]
        hi = wall["inset"]
        a, b = wall["normal"]
        p, q = d["segment"]
        throat = sh.Polygon([(x + a * z, y + b * z) for (x, y), z in ((p, lo), (q, lo), (q, hi), (p, hi))])
        checks.append(("opening", key, throat))
        checks.extend(("swing", key, sh.Polygon(leaf["sweep"])) for leaf in d["leaves"])
        for slide in d["sliders"]:
            for kind in ("panel", "travel"):
                swept = sh.LineString(slide[kind]).buffer(0.025, cap_style="flat")
                checks.append(("track", key, swept))
    hits = set()
    for i, j in zip(*tree.query([item[2] for item in checks])):
        kind, key, g = checks[i]
        if (boxes[j] & g).area > AREA:
            hits.add((kind, labels[j], key))
    for kind, label, key in sorted(hits):
        issues.append(f"column_{kind}:{label}/{key}")
    counts = Counter(kind for kind, _, _ in hits)
    values = {"column_" + kind: counts[kind] for kind in ("opening", "swing", "track", "furniture")}
    shell = sh.union_all(boxes)
    solid = shape(plan["solid"])
    values["column_area_m2"] = round(shell.area, 6)
    values["column_wall_m2"] = round((shell & solid).area, 6)
    values["column_embedded"] = sum(1 for column in boxes if solid.covers(column))
    return values


def spans(mass, x, y, points):
    """Compare actual supports along one axis, including spans over skipped grid points."""
    lines = defaultdict(list)
    for i, j in points:
        lines["x", j].append(i)
        lines["y", i].append(j)
    details = []
    lengths = []
    for (direction, k), indices in sorted(lines.items()):
        for a, b in pairwise(sorted(indices)):
            nodes = [(u, k) if direction == "x" else (k, u) for u in range(a, b + 1)]
            locations = [[x[i], y[j]] for i, j in nodes]
            segment = sh.LineString([locations[0], locations[-1]])
            if not mass.covers(segment):
                continue
            d = round(segment.length, 6)
            lengths.append(d)
            skipped = locations[1:-1]
            if d < 3 or d > 10 or skipped:
                details.append(
                    {
                        "axis": direction,
                        "ids": [points[nodes[0]], points[nodes[-1]]],
                        "length_m": d,
                        "skipped": skipped,
                    }
                )
    return {
        "grid_measured_spans": len(lengths),
        "grid_min_span_m": min(lengths, default=None),
        "grid_max_span_m": max(lengths, default=None),
        "grid_short_spans": sum(d < 3 for d in lengths),
        "grid_long_spans": sum(d > 10 for d in lengths),
        "grid_breaks": sum(bool(v["skipped"]) for v in details),
        "grid_span_details": details,
    }
