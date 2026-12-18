"""Recursive campus slicing with frontage sharing, nested waiting and site-driven cut budgets."""

from collections import defaultdict
from math import log
from random import Random

import numpy as np
import shapely as sh

from tools.layout10.doors import COUNTERS, STAFF
from tools.layout10.location import domain
from tools.layout10.partition import bundles, catchment, corridor
from tools.layout10.walls import network

from .slicing_front import steps
from .slicing_shapes import shapes, waiting


def _ordered(project, rooms, required, rng, intent, u, v, t, nested):
    # Each designated suite is an indivisible subtree. Taking its members out
    # before processing the next one prevents duplicate clinic placement.
    regular, suites = rooms, []
    for key in project.get("joint_program", {}).get("mandatory_halls", []):
        assignment = project | {"joint_program": {"mandatory_halls": [key]}}
        regular, pair = catchment(regular, assignment)
        suites.append(pair)
    groups = defaultdict(list)
    for block in bundles(regular, required):
        groups[block[0]["group"]].append(block)
    for hall, members in suites:
        unit = next(u for u in project["waiting_units"] if u["hall"] == hall["id"])
        hall = hall | {
            "served": True,
            "minimum_seats": max(hall["minimum_seats"], unit.get("minimum_seats", 0)),
        }
        groups[hall["group"]].append([hall, *members])
    order = list(groups)
    rng.shuffle(order)
    for a, b in intent.get("near", []):
        if a in order and b in order and a != b:
            order.remove(b)
            order.insert(order.index(a) + 1, b)
    focus = intent.get("focus")
    directions = {"east": (1, 0), "west": (-1, 0), "north": (0, 1), "south": (0, -1)}
    direction = directions.get(intent.get("side"), (0, 0))
    lateral = sum(x * y for x, y in zip(direction, u))
    forward = sum(x * y for x, y in zip(direction, v))
    if focus in order:
        order.remove(focus)
        index = (len(order) if lateral > 0 else 0) if lateral else (0 if forward < 0 else len(order) // 2)
        order.insert(index, focus)

    def priority(block):
        kinds = {r["kind"] for r in block}
        if kinds & COUNTERS:
            return 0
        if kinds & {"hall", "nurse_station"}:
            return 2
        if "consultation" in kinds:
            return 3
        if kinds & STAFF:
            return 5
        return 4

    for g in order:
        row = groups[g]
        rng.shuffle(row)
        if nested:
            chairs = [b for b in row if len(b) == 1 and b[0]["kind"] == "hall"]
            accessible = [b for b in row if len(b) == 1 and b[0]["kind"] == "consultation"]
            if len(chairs) == 1 and len(accessible) >= 4:
                unit = chairs[0]
                members = [b[0] for b in accessible[:4]]
                if waiting(unit[0], members, t):
                    unit[0] = unit[0] | {"served": True}
                    unit.extend(members)
                    for b in accessible[:4]:
                        row.remove(b)
        row.sort(key=priority)
        if intent.get("public") == "central":
            offset = len(row) // 3
            row[:] = row[-offset:] + row[:-offset]
        yield from row


def _budget(land, anchor, along):
    """Project usable land onto both banks of the arrival axis *before* partitioning."""
    across = 1 - along
    lo = land.bounds[:2]
    hi = land.bounds[2:]
    a = anchor[across]
    b = anchor[along]
    v_sign = 1 if b < land.centroid.coords[0][along] else -1
    v = (v_sign, 0) if along == 0 else (0, v_sign)
    u = (0, 1) if along == 0 else (1, 0)
    width = hi[across] - lo[across]
    depth = hi[along] - lo[along]
    split = min(hi[across] - 0.3 * width, max(lo[across] + 0.3 * width, a))
    bounds = list(land.bounds)
    bounds[across + 2] = split
    share = land.intersection(sh.box(*bounds)).area / land.area
    return u, v, width, depth, min(0.73, max(0.27, share))


def _cut_order(units, target):
    masses = [sum(r["target"] for r in row) for row in units]
    total = sum(masses)
    prior = 0
    costs = []
    for k, mass in enumerate(masses[:-1], 1):
        prior += mass
        fraction = prior / total
        if 0.19 <= fraction <= 0.81:
            boundary = units[k][0]["group"] != units[k - 1][0]["group"]
            costs.append((abs(fraction - target) - 0.11 * boundary, k))
    return [k for _, k in sorted(costs)]


def _pairs(units, target, ratio, t):
    produce = shapes(units, t)
    alternatives = []
    for k in _cut_order(units, target)[:4]:
        for left in produce(0, k):
            for right in produce(k, len(units)):
                for i, j in ((5, 5), (3, 7), (7, 3)):
                    width = left.reach[i] + right.reach[j] + 3.9
                    depth = max(left.front[i], right.front[j])
                    waste = abs(left.front[i] - right.front[j]) / depth
                    cost = abs(log(width / depth / ratio)) + 0.7 * waste + 0.04 * (left.loss + right.loss)
                    alternatives.append((cost, k, left, right, left.front[i], right.front[j]))
        if len(alternatives) > 12:
            break
    return sorted(alternatives, key=lambda item: item[0])


def _origin(land, anchor, u, v, w, h, lengths, ext):
    """Test the two independent envelopes plus the common street against actual setbacks."""
    axis = u.index(1)
    forward = v[1 - axis]
    bounds = land.bounds
    x0 = bounds[axis] + w[0] + ext
    x1 = bounds[axis + 2] - w[1] - 3.9 - ext
    y0 = bounds[1 - axis] + ext
    y1 = bounds[3 - axis] - h - ext
    if x1 < x0 or y1 < y0:
        return
    x, y = np.meshgrid(np.linspace(x0, x1, 17), np.linspace(y0, y1, 17))
    x, y = x.ravel(), y.ravel() + (h if forward == -1 else 0)
    a, b = anchor[axis], anchor[1 - axis]
    price = np.hypot(a - x - 1.95, b - y)
    for offset, size, length in ((-w[0], w[0], lengths[0]), (0, 3.9, h), (3.9, w[1], lengths[1])):
        i, j = x + offset - ext, x + offset + size + ext
        l, r = np.minimum(y, y + forward * length) - ext, np.maximum(y, y + forward * length) + ext
        parts = sh.box(i, l, j, r) if axis == 0 else sh.box(l, i, r, j)
        valid = sh.covers(land, parts)
        if not valid.any():
            return
        x, y, price = x[valid], y[valid], price[valid]
    index = price.argmin()
    point = (float(x[index]), float(y[index]))
    return point if axis == 0 else point[::-1]


def _draw(left, right, l, r, origin, u, v):
    def xy(x, y):
        return tuple(base + a * x + b * y for base, a, b in zip(origin, u, v))

    end = xy(3.9, max(l, r))
    main = [min(i, j) for i, j in zip(origin, end)] + [max(i, j) for i, j in zip(origin, end)]
    result = [corridor("M-slice", main, "公共通廊")]
    left.draw(l, lambda i, j: xy(-j, i), "M-slice", result)
    right.draw(r, lambda i, j: xy(3.9 + j, i), "M-slice", result)
    return result


def _usable(rooms, t, outer):
    passages = set()
    for room in rooms:
        room.pop("served", None)
        room["box"] = [round(x, 6) for x in room["box"]]
        if room["kind"] != "corridor":
            continue
        passages.add(room["id"])
        x, y, u, v = room["box"]
        if min(u - x, v - y) < 2.8:
            return False
    if len(passages) < 2:
        return False
    for w in network(rooms, t, outer):
        if len(w["spaces"]) == 2 and passages.issuperset(w["spaces"]) and w["length"] < 1.45:
            return False
    return True


def candidates(project, rooms, required, seed, inner, outer, intent):
    """Yield independently closed recursive cuts, ready for downstream wall and route audits."""
    land = domain(project)
    if land.area <= sum(r["target"] for r in rooms):
        return
    sh.prepare(land)
    anchor = project["layout_site"]["entrance_anchors"][0]["point"]
    center = land.centroid.coords[0]
    first = max(range(2), key=lambda i: abs(center[i] - anchor[i]))
    rng = Random(seed)
    for turn in range(8):
        along = first if turn % 2 == 0 else 1 - first
        u, v, width, depth, target = _budget(land, anchor, along)
        nested = (turn // 2 % 2 == 0) == (intent.get("public") == "distributed")
        units = list(_ordered(project, rooms, required, rng, intent, u, v, inner, nested))
        if turn < 4:
            ext = outer - inner / 2 + 0.0001
            for result, profiles in steps(units, u, v, land, anchor, inner, ext, target):
                if _usable(result, inner, outer):
                    yield (
                        result,
                        {
                            "algorithm": "slicing",
                            "axis": list(v),
                            "land_share": target,
                            "domains": profiles,
                            "branches": sum(r["kind"] == "corridor" for r in result),
                            "nested_waits": sum(r.get("through", False) for r in result),
                        },
                    )
                    break
            else:
                profiles = None
            if profiles:
                continue
        ratio = (width / depth) ** 0.65
        for _, k, left, right, l, r in _pairs(units, target, ratio, inner)[:9]:
            size = left.depth(l), right.depth(r)
            origin = _origin(land, anchor, u, v, size, max(l, r), (l, r), outer - inner / 2 + 0.0001)
            if origin is None:
                continue
            result = _draw(left, right, l, r, origin, u, v)
            if not _usable(result, inner, outer):
                continue
            yield (
                result,
                {
                    "algorithm": "slicing",
                    "axis": list(v),
                    "land_share": target,
                    "split": k,
                    "extents": [l, r],
                    "branches": sum(r["kind"] == "corridor" for r in result),
                    "nested_waits": sum(r.get("through", False) for r in result),
                },
            )
            break
