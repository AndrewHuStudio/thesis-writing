"""Combine local solutions with a variable public hub, building frontage and approach."""

from dataclasses import dataclass
from itertools import permutations, product
from math import dist
from shapely import box, union_all
from tools.layout_design import polygon
from .units import variations, front_priority


@dataclass
class Trial:
    units: tuple
    faces: tuple
    shapes: dict
    links: list
    outside: list
    score: float
    moved: list
    approach: float
    merged: list


def turn(rect, origin, axis):
    x, y = origin
    dx, dy = axis
    u, v, a, b = rect.bounds

    def pt(i, j):
        return round(x + dy * i + dx * j, 3), round(y - dx * i + dy * j, 3)

    return box(*pt(u, v), *pt(a, b))


def oriented_site(site):
    valid = union_all([polygon(b) for b in site["buildable_areas"]])
    for obj in site.get("fixed", []):
        valid = valid.difference(polygon(obj))
    return valid


def forms(order):
    for west, east in product([False, True], repeat=2):
        n = len(order) - int(west) - int(east)
        if n > 0:
            yield (("W",) if west else ()) + ("N",) * n + (("E",) if east else ())


def frame(units, faces, south, spacing, ring=None):
    """Support multiple wings on any accessible face and a shared reception strip."""
    north = [u for u, f in zip(units, faces) if f == "N"]
    span = round(sum(u.width for u in north) + spacing * (len(north) - 1), 3)
    facesouth = sum(round(r.area / 5, 3) for r in south)
    width = max(span, round(facesouth + 4.2, 3))
    h = 6.0 if len(north) < len(units) else 3.6
    if ring:
        width = max(width, ring[0])
        h = ring[1]
    dock_y = h / 2 + (ring[3] if ring else 0)
    base = -width / 2
    docks = []
    x = -span / 2
    for u, f in zip(units, faces):
        if f == "N":
            docks.append(((round(x, 3), h), (0, 1)))
            x += u.width + spacing
        elif f == "W":
            docks.append(((base, dock_y - u.width / 2), (-1, 0)))
        else:
            docks.append(((-base, dock_y + u.width / 2), (1, 0)))
    return width, h, docks


def place(units, faces, south, spacing, entry, axis, domain, shifts, limit, ring=None):
    width, h, docks = frame(units, faces, south, spacing, ring)
    dx, dy = axis
    x0, y0 = entry["point"]
    lo, bot, hi, top = domain.bounds
    # Screen the full extent of each wing before building any room geometry.
    footprint = [box(-width / 2, 0, width / 2, h)]
    for u, (o, d) in zip(units, docks):
        footprint.append(turn(box(0, 0, u.width, u.length), o, d))
    apron = 5 if south else 3.6
    footprint.append(box(-width / 2 if south else -2.1, -apron, width / 2 if south else 2.1, 0))
    hole = box(-width / 2 + ring[2], ring[2], width / 2 - ring[2], h - ring[2]) if ring else None
    anchor = None
    for lateral, forward in shifts:
        p = (round(x0 + forward * dx + lateral * dy, 3), round(y0 + forward * dy - lateral * dx, 3))
        if not (lo <= p[0] <= hi and bot <= p[1] <= top):
            continue
        origin = (p[0] + apron * dx, p[1] + apron * dy)

        def inside(i, rect):
            extent = turn(rect, origin, axis)
            if ring and i == 0:
                extent = extent - turn(hole, origin, axis)
            return domain.covers(extent)

        if all(inside(i, rect) for i, rect in enumerate(footprint)):
            anchor = p
            break
    if anchor is None:
        return None
    shapes = {"main": footprint[0]}
    links = []
    for u, (o, d) in zip(units, docks):
        shapes.update({k: turn(v, o, d) for k, v in u.rects.items()})
        links += u.links
    # The shared reception bank is solved by testing all cuts for a central entrance.
    spans = [round(r.area / 5, 3) for r in south]
    cut = min(range(len(south) + 1), key=lambda i: abs(sum(spans[:i]) - sum(spans[i:])))
    slot = (sum(spans[:cut]) - sum(spans[cut:])) / 2
    start, stop = slot - 2.1, slot + 2.1
    entry_id = entry["id"].split(":")[1]
    shapes[entry_id] = box(round(start, 3), -apron, round(stop, 3), 0)
    links.append((entry_id, "main"))
    cursor = -(sum(spans) + 4.2) / 2
    for j, (r, w) in enumerate(zip(south, spans)):
        if j == cut:
            cursor = stop
        end = round(cursor + w, 3)
        shapes[r.id] = box(round(cursor, 3), -5, end, 0)
        links.append((r.node, "main"))
        cursor = end
    shapes = {k: turn(v, origin, axis) for k, v in shapes.items()}
    if ring:
        shapes["main"] = shapes["main"] - turn(hole, origin, axis)
    outside = [
        [round(anchor[0] + (slot + i) * dy, 3), round(anchor[1] - (slot + i) * dx, 3)] for i in (-0.6, 0.6)
    ]
    merged = []
    excess = len(shapes) - limit
    for u in units:
        if excess <= 0:
            break
        if u.mode != "bypass":
            continue
        k = "branch_" + u.key
        hub = union_all([shapes["main"], shapes[k]])
        if hub.geom_type != "Polygon":
            continue
        shapes["main"] = hub
        del shapes[k]
        merged.append(k)
        links = [("main" if a == k else a, "main" if b == k else b) for a, b in links]
        excess -= 1
    if excess > 0:
        return None
    links = sorted(set(tuple(sorted((a, b))) for a, b in links if a != b))
    approach = dist(entry["point"], [(a + b) / 2 for a, b in zip(*outside)])
    risk = sum(u.risk for u in units)
    score = width * h / 10 + approach + max(u.length for u in units) + risk
    return Trial(units, faces, shapes, links, outside, score, [r.node for r in south], approach, merged)


def search(project, entry, groups, rooms, data, journal):
    site = project["layout_site"]
    domain = oriented_site(site | {"fixed": project.get("fixed_objects", [])})
    from shapely import prepare

    prepare(domain)
    x, y = entry["point"]
    west, south, east, north = domain.bounds
    axis = min(
        (
            (abs(x - west), (1, 0)),
            (abs(x - east), (-1, 0)),
            (abs(y - south), (0, 1)),
            (abs(y - north), (0, -1)),
        )
    )[1]
    offsets = sorted(
        [
            (v, w)
            for v in (0, -5, 5, -10, 10, -18, 18, -25, 25, -32, 32)
            for w in (6, 7, 8, 9, 10, 12, 15, 20, 26, 34, 42, 52)
        ],
        key=lambda p: p[1] + abs(p[0]),
    )
    mandatory = project["joint_program"].get("mandatory_halls", [])
    counts = data["counts"]
    # Priorities only: the survey does not grant or prohibit access in this commission.
    q = counts["hall"] / counts["clinics"]
    families = {}
    for front in (False, True):
        moved = sorted(
            [
                r
                for r in rooms
                if front and r.public and r.kind in ("pharmacy", "registration", "pharmacy_counter")
            ],
            key=front_priority,
        )
        if front and not moved:
            continue
        menus = {}
        for g, (hall, members) in groups.items():
            menus[g] = list(
                variations(
                    hall,
                    [r for r in members if r not in moved],
                    hall.id in mandatory,
                    journal["rejected"],
                    data,
                )
            )
        for combination in product(*menus.values()):
            mix = sum(u.direct for u in combination)
            loops = sum(u.mode == "bypass" for u in combination)
            goal = round(q * sum(r.kind == "consultation" for r in rooms))
            # Retain alternatives with distinct circulation, orientation and public placement.
            across = sum(u.mode == "cross" for u in combination)
            style = "联通" if loops else "厅廊混合" if mix else "穿厅"
            for order in permutations(combination):
                for faces in forms(order):
                    for gap in [0, 6] if faces.count("N") >= 2 else [0]:
                        journal["tested"] += 1
                        if len(rooms) + 2 + len(order) - loops > 60:
                            continue
                        width, h, docks = frame(order, faces, moved, gap)
                        loads = [
                            dist((0, 0), (a + v * u.width / 2, b - t * u.width / 2))
                            + (u.length + u.width / 2 if u.mode == "cross" else u.length)
                            for u, ((a, b), (t, v)) in zip(order, docks)
                        ]
                        score = (
                            max(loads)
                            + sum(loads) / 10
                            + sum(u.risk for u in order)
                            + abs(mix - goal) * 0.6
                            + width * h / 14
                        )
                        family = (style, front, faces.count("N"), gap, across)
                        group = families.setdefault(family, [])
                        if len(group) < 16 or score < group[-1][0]:
                            group.append((score, order, faces, moved, gap))
                            group.sort(key=lambda row: row[0])
                            del group[16:]
    proposals = []
    for key, options in families.items():
        for _, order, faces, bank, gap in options:
            option = place(order, faces, bank, gap, entry, axis, domain, offsets, 60)
            if option:
                proposals.append((key, option))
                break
        else:
            journal["rejected"].append(dict(family=list(key), reason="site envelope or budget"))
    return proposals, (axis, domain, offsets)


def improve(best, entry, context, rooms, groups, metrics, data, journal):
    """Reassemble the measured best's wings. Recover access length by moving shared functions."""
    axis, domain, shifts = context
    if not metrics.get("extended"):
        return
    detour = metrics["extended"]["median_m"] - metrics["median_m"]
    if detour <= 0:
        return
    bank = sorted(
        [r for r in rooms if r.public and r.kind in ("pharmacy", "registration", "pharmacy_counter")],
        key=front_priority,
    )
    if not bank:
        return
    rebuilt = []
    for u in best.units:
        hall, rows = groups[u.key]
        opts = variations(hall, [r for r in rows if r not in bank], False, journal["rejected"], data)
        matched = [v for v in opts if v.mode == u.mode]
        if not matched:
            return
        rebuilt.append(min(matched, key=lambda v: abs(v.depth - u.depth)))
    for reverse in (False, True):
        front = bank[::-1] if reverse else bank
        if [r.node for r in front] == best.moved:
            continue
        t = place(rebuilt, best.faces, front, 0, entry, axis, domain, shifts, 60)
        if t:
            yield t, dict(
                parent=metrics["candidate"],
                added_walk_m=round(detour, 3),
                change="将挂号与药房移到公共分流厅入口侧，复算厅位、各区进深、门及全程",
            )
