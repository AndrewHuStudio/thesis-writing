"""Metric drawing geometry, kept independent from the solver and its review."""

from itertools import pairwise
from math import floor, isfinite

import pymupdf as pdf
from shapely import STRtree, union_all
from shapely.geometry import box, shape

from experiments.layout10.draw import BASE, GREY, INK, SEA, hue

GRID = "527A8A"
PIER = "AB1C50"
GRID_MODES = {"free": "无柱对照", "fixed": "固定柱网", "joint": "协同柱网"}
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXY"


def mm(value):
    """Round measured lengths to the nearest millimetre for displayed dimensions only."""
    if value < 0 or not isfinite(value):
        raise ValueError(f"Invalid dimension {value}")
    return str(floor(value * 1000 + 0.50000001))


def tag(axis, index):
    if axis == "x":
        return str(index + 1)
    result = ""
    while index >= 0:
        index, offset = divmod(index, len(LETTERS))
        result = LETTERS[offset] + result
        index -= 1
    return result


def validate(plan):
    grid = {"x": [], "y": [], "columns": [], "mode": "free"} | plan.get("grid", {})
    if grid["mode"] not in GRID_MODES:
        raise ValueError(f"Unknown structural mode {grid['mode']}")
    for k in ("x", "y"):
        pts = sorted(grid[k])
        if not all(map(isfinite, pts)) or any(b <= a for a, b in pairwise(pts)):
            raise ValueError(f"Duplicate or invalid axis {k}")
        grid[k] = pts
    ids = set()
    for item in grid["columns"]:
        x, y, u, v = item["box"]
        if not all(map(isfinite, (x, y, u, v))) or u <= x or v <= y or item["id"] in ids:
            raise ValueError(f"Invalid column {item['id']}")
        ids.add(item["id"])
    if grid["mode"] == "free" and ids:
        raise ValueError("Free case contains columns")
    return grid


def measurements(plan):
    """Use actual wall extents and inside-face room rectangles. No module rounding."""
    grid = validate(plan)
    bounds = shape(plan["solid"]).bounds
    sizes = {}
    usable = {}
    columns = [box(*item["box"]) for item in grid["columns"]]
    tree = STRtree(columns)
    for r in plan["rooms"]:
        x, y, u, v = r["clear"]
        if u <= x or v <= y or r["id"] in sizes:
            raise ValueError(f"Invalid room {r['id']}")
        sizes[r["id"]] = [mm(u - x), mm(v - y)]
        floor = box(x, y, u, v)
        part = [columns[i] for i in tree.query(floor)]
        usable[r["id"]] = round((floor - union_all(part)).area if part else floor.area, 6)
    result = {
        "room_mm": sizes,
        "bounds_m": list(bounds),
        "mode": grid["mode"],
        "room_usable_m2": usable,
        "outside_mm": [mm(bounds[2] - bounds[0]), mm(bounds[3] - bounds[1])],
    }
    result["axes_m"] = {
        axis: {tag(axis, i): coord for i, coord in enumerate(grid[axis])} for axis in ("x", "y")
    }
    result["bays_mm"] = {axis: [mm(q - p) for p, q in pairwise(grid[axis])] for axis in ("x", "y")}
    result["columns_m"] = {c["id"]: c["box"] for c in grid["columns"]}
    return result


def view_bounds(plan, overlay):
    x, y, u, v = shape(plan["solid"]).bounds
    if not overlay:
        return x, y, u, v
    grid = validate(plan)
    xs = [x, u, *grid["x"]]
    ys = [y, v, *grid["y"]]
    for column in grid["columns"]:
        a, b, c, d = column["box"]
        xs.extend([a, c])
        ys.extend([b, d])
    return min(xs), min(ys), max(xs), max(ys)


def tick(g, x, y, tone):
    g.line((x - 4, y + 4), (x + 4, y - 4), tone, 1.65)


def dimension(g, a, b, at, value, vertical, *, bold=False, tone=GREY, lane=None):
    """Draw a dimension line between projected endpoints in page coordinates."""
    if b <= a:
        raise ValueError("Dimension span must be positive")
    size = min(18 if bold else 15, (b - a) / (len(value) * 0.6 + 0.75)) if lane is None else 12
    mid = (a + b) / 2
    offset = at - 15 * (lane or 0)
    if lane is not None:
        width = len(value) * size * 0.29 + 1
        if lane:
            origin = (at, mid) if vertical else (mid, at)
            end = (offset, mid) if vertical else (mid, offset)
            g.line(origin, end, tone, 0.5)
        region = (
            (offset - 17, mid - width, offset - 4, mid + width)
            if vertical
            else (mid - width, offset - 17, mid + width, offset - 4)
        )
        g.rect(*region, BASE)
    if vertical:
        g.line((at, a), (at, b), tone, 0.7)
        tick(g, at, a, tone)
        tick(g, at, b, tone)
        font = "CB" if bold else "CN"
        w = pdf.get_text_length(value, fontsize=size)
        g.shape.insert_text(
            (offset - 6, mid + w / 2), value, rotate=90, fontname=font, color=hue(tone), fontsize=size
        )
    else:
        g.line((a, at), (b, at), tone, 0.7)
        tick(g, a, at, tone)
        tick(g, b, at, tone)
        g.text(mid, offset - 6, value, size, tone, bold, 0.5)


def outside(g, f, record):
    """Overall size is the maximum outside-to-outside wall span in each direction."""
    x, y, u, v = record["bounds_m"]
    a, b = f((x, v))
    c, d = f((u, y))
    for i in (a, c):
        g.line((i, b - 41), (i, b - 70), GREY, 0.65)
    for j in (b, d):
        g.line((c + 41, j), (c + 82, j), GREY, 0.65)
    w, h = record["outside_mm"]
    dimension(g, a, c, b - 55, w, False, bold=True, tone=INK)
    dimension(g, b, d, c + 70, h, True, bold=True, tone=INK)


def spread(centres, gap):
    """Minimum-displacement labels with non-overlap, ordered along a paper margin."""
    runs = []
    for i, pos in enumerate(centres):
        runs.append([pos - i * gap, 1])
        while len(runs) > 1 and runs[-2][0] > runs[-1][0]:
            p, n = runs.pop()
            q, m = runs.pop()
            runs.append([(n * p + m * q) / (m + n), n + m])
    positions = [p for p, n in runs for _ in range(n)]
    return [pos + i * gap for i, pos in enumerate(positions)]


def label_lanes(spans):
    """Keep every number at the true bay midpoint. Tight neighbours take separate rows."""
    ends = []
    for (a, p, _), (b, q, _) in spans:
        mid = (a + b) / 2
        radius = 3.6 * len(mm(abs(p - q))) + 1.5
        lane = next((i for i, end in enumerate(ends) if mid - radius > end), len(ends))
        if lane == len(ends):
            ends.append(0)
        ends[lane] = mid + radius
        yield lane


def axes(g, f, record, frame, clip=None):
    """Bubbles run left to right for X, bottom to top for Y. Never infer missing piers."""
    x, y, u, v = frame
    for axis in ("x", "y"):
        vertical = axis == "y"
        positions = []
        for name, coord in record["axes_m"][axis].items():
            pos = f((0, coord))[1] if vertical else f((coord, 0))[0]
            if clip and not ((y < pos < v) if vertical else (x < pos < u)):
                continue
            positions.append((pos, coord, name))
            i, j = ((x - 56, pos), (u + 12, pos)) if vertical else ((pos, y - 12), (pos, v + 63))
            g.shape.draw_line(i, j)
            g.shape.finish(color=hue(GRID), width=0.8, dashes="[14 4 2 4] 0", closePath=False)
        positions.sort()
        labels = spread([pos for pos, _, _ in positions], 33)
        for (pos, _, name), mid in zip(positions, labels, strict=True):
            cx, cy = (x - 105, mid) if vertical else (mid, v + 105)
            p = (x - 56, pos) if vertical else (pos, v + 63)
            q = (cx + 16, mid) if vertical else (mid, cy - 16)
            g.path([p, q, (cx, cy)], GRID, 0.75)
            g.dot((cx, cy), 13.5, BASE, GRID)
            g.text(cx, cy + 4.7, name, 14.5, GRID, True, 0.5, 21)
        spans = list(pairwise(positions))
        for ((a, p, _), (b, q, _)), lane in zip(spans, label_lanes(spans), strict=True):
            base = x - 42 if vertical else v + 61
            dimension(g, a, b, base, mm(abs(q - p)), vertical, tone=GRID, lane=lane)


def column_boxes(g, f, record):
    for bounds in record["columns_m"].values():
        f.rect(g, bounds, PIER, BASE, 0.76)
        x, y, u, v = bounds
        if min(u - x, v - y) * f.s > 9:
            f.rect(g, bounds, None, "802B20", 0.65)


def symbol_key(g, x, y, label):
    g.rect(x, y - 13, x + 14, y + 1, PIER)
    g.text(x + 26, y, label, 16, INK)
    g.line((x + 174, y - 6), (x + 212, y - 6), GRID, 1)
    g.dot((x + 193, y - 6), 10, BASE, GRID)
    g.text(x + 193, y - 2, "A", 12, GRID, True, 0.5)
    g.text(x + 222, y, "轴号", 16, SEA)
