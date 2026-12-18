"""Metric room witnesses migrated from 02D/F. A fit is sufficient, never a code verdict."""

from copy import deepcopy
from itertools import combinations

from shapely import LineString, Polygon, box, union_all

from tools.layout_equipment import station
from tools.layout_network.navigation import Navigation, inset


def dual_room(poly, doors, rooms, identifier, shift):
    """Sufficient witness for two activity zones and a continuous clear access strip."""
    if len(doors) != 2 or not poly.equals(poly.envelope):
        return None
    segments = [LineString(d["segment"]) for d in doors]
    if any(abs(g.length - 1.2) > 1e-6 for g in segments):
        return None
    cross = 0 if segments[0].bounds[1] == segments[0].bounds[3] else 1
    along = 1 - cross
    sides = [s.bounds[along] for s in segments]
    if any(g.bounds[along] != g.bounds[along + 2] for g in segments):
        return None
    if sorted(sides) != [poly.bounds[along], poly.bounds[along + 2]]:
        return None
    lo, hi = poly.bounds[cross], poly.bounds[cross + 2]
    start, end = poly.bounds[along], poly.bounds[along + 2]
    common = []
    for door in doors:
        peer = door["to_id"] if door["from_id"] == identifier else door["from_id"]
        common.append((poly.boundary & rooms[peer].boundary).bounds)
    u = max(b[cross] for b in common) + 0.05
    v = min(b[cross + 2] for b in common) - 0.05 - 1.2
    if not shift:
        u = max(s.bounds[cross] for s in segments)
        v = min(s.bounds[cross] for s in segments)
    if u > v + 1e-6:
        return None

    def xy(x, y):
        return [round(t, 4) for t in ((x, y) if cross == 0 else (y, x))]

    def rectangle(a, b, c, d):
        return [*xy(a, b), *xy(c, d)]

    for left in (u, v):
        for low in (True, False):
            clear = left - lo if low else hi - left - 1.2
            for dw, dh in ((1.65, 1.85), (1.85, 1.65)):
                if clear < max(1.55, dw) - 1e-6 or end - start < 2.8 + dh - 1e-6:
                    continue
                a, b = (lo, lo) if low else (hi - 1.55, hi - dw)
                return dict(
                    bed=rectangle(a, start, a + 1.55, start + 2.8),
                    desk=rectangle(b, end - dh, b + dw, end),
                    lane=rectangle(left, start, left + 1.2, end),
                    openings={d["id"]: [xy(left, y), xy(left + 1.2, y)] for d, y in zip(doors, sides)},
                )
    return None


def clear_after_seating(poly, doors, seats):
    """Verify that every door still connects to the first one after subtracting all seats."""
    if not doors:
        return False
    free = poly.difference(union_all([box(*rect) for rect in seats]))
    nav = Navigation(free)
    first, *others = [list(d.coords) for d in doors]
    return nav.component(inset(free, first)) is not None and all(nav.path(first, d) for d in others)


def waiting_test(key, poly, audit, *, multiple_walls=False):
    lines = [
        LineString(part["points_m"])
        for flow in audit["circulation"]
        if flow["kind"] == "patient"
        for part in flow["parts"]
        if part["space_id"] == key and len(part["points_m"]) > 1
    ]
    doors = [LineString(d["segment_m"]) for d in audit["openings"] if key in (d["from_id"], d["to_id"])]
    paths = union_all(lines)
    reserve = union_all([paths.buffer(0.6)] + [d.buffer(0.9) for d in doors])
    x, y, u, v = poly.bounds
    alternatives = []
    for axis in (0, 1):
        for side in (0, 1):
            start, stop = (x, u) if not axis else (y, v)
            at = ((y, v - 1.2) if not axis else (x, u - 1.2))[side]
            choices = []
            for i in range(int((stop - start) / 0.6)):
                t = start + 0.6 * i
                seat = box(t, at, t + 0.6, at + 1.2) if not axis else box(at, t, at + 1.2, t + 0.6)
                if poly.buffer(1e-6).covers(seat) and (seat & reserve).area < 1e-8:
                    choices.append(seat.bounds)
            alternatives.append(choices)
    if multiple_walls:
        from tools.layout08.portals import wall_sets

        alternatives.extend(wall_sets(poly, reserve))
    accepted = next(
        (
            seats
            for seats in sorted(alternatives, key=len, reverse=True)
            if seats and clear_after_seating(poly, doors, seats)
        ),
        [],
    )
    return dict(seats=accepted, outside_band=poly.area - (paths.buffer(0.6) & poly).area)


def frame(poly, door, flip):
    """Map a local horizontal entry edge onto one of four actual room faces."""
    x, y, a, b = poly.bounds
    (u, v), (s, t) = door["segment"]
    if u == s:
        w, d = b - y, a - x

        def xy(i, j):
            return [round(x + j if u == x else a - j, 3), round(b - i if flip else y + i, 3)]

    else:
        w, d = a - x, b - y

        def xy(i, j):
            return [round(a - i if flip else x + i, 3), round(y + j if v == y else b - j, 3)]

    return round(w, 3), round(d, 3), xy


def clinical(poly, doors, kind, move):
    treatment = kind == "treatment"
    if not poly.equals(poly.envelope) or len(doors) != (2 if treatment else 1):
        return None
    for flip in (False, True):
        w, d, xy = frame(poly, doors[0], flip)
        if treatment:
            if w < 6.15 or d < 3.5:
                continue
            # 1.4 m clear internal link between adjacent doors, worktop and operator on far side.
            zones = dict(
                link=(0, 0, 1.6, d),
                bed_zone=(1.6, 0.1, 4.7, 2.7),
                counter=(5.55, 0.1, 6.15, 2.7),
                activity=(4.7, 0.1, 5.55, 2.7),
            )
            items = dict(couch=(2.8, 1.05, 4.7, 1.75))
            segments = [[xy(0.2, 0), xy(1.6, 0)], [xy(0, 0.2), xy(0, 1.6)]]
        else:
            if w < 3.35 or d < 4.2:
                continue
            zones = dict(
                lane=(1.6, 0, 2.8, d - 1.85),
                bed_zone=(0, d - 2.8, 1.6, d),
                desk_zone=(1.6, d - 1.85, 3.25, d),
                basin=(0, 0.15, 0.5, 0.75),
                washing=(0.5, 0.05, 1.6, 0.9),
            )
            items = dict(
                couch=(0, d - 1.9, 0.7, d),
                desk=(1.6, d - 1.25, 2.85, d - 0.65),
                patient=(1.9, d - 1.80, 2.4, d - 1.30),
                doctor=(2, d - 0.6, 2.5, d - 0.1),
            )
            segments = [[xy(1.6, 0), xy(2.8, 0)]]
        if not all(poly.boundary.buffer(1e-6).covers(LineString(seg)) for seg in segments):
            continue
        if treatment:
            edge = LineString([xy(0, 0), xy(0, d)])
            if not edge.covers(LineString(doors[1]["segment"])):
                continue
        if not move and any(
            not LineString(r["segment"]).equals(LineString(s)) for r, s in zip(doors, segments)
        ):
            continue

        def placed(data):
            return {k: box(*xy(i, j), *xy(u, v)).bounds for k, (i, j, u, v) in data.items()}

        result = dict(
            zones=placed(zones),
            items=placed(items),
            openings={r["id"]: seg for r, seg in zip(doors, segments)},
        )
        pieces = [box(*rect) for rect in result["zones"].values()]
        if not all(poly.buffer(1e-7).covers(a) for a in pieces):
            continue
        if any((a & b).area > 1e-7 for a, b in combinations(pieces, 2)):
            continue
        return result
    return None


def connections(layout, k, types):
    def order(door):
        return not any(types.get(x) == "corridor" for x in [door["from_id"], door["to_id"]])

    return sorted([r for r in layout["openings"] if k in (r["from_id"], r["to_id"])], key=order)


def room_witnesses(layout, types, move=False):
    rooms = {
        row["id"]: Polygon(row["polygon"]["exterior"], row["polygon"]["holes"]) for row in layout["spaces"]
    }
    updated = deepcopy(layout)
    fits, changed = {}, []
    for key, kind in types.items():
        if kind != "consultation":
            continue
        doors = connections(updated, key, types)
        shape = rooms[key]
        if len(doors) == 2 and all(d["to_id"] is not None for d in doors):
            fit = station(dual_room(shape, doors, rooms, key, move), shape)
        else:
            fit = clinical(shape, doors, kind, move)
        fits[key] = fit
        if fit and move:
            for door in doors:
                segment = fit["openings"][door["id"]]
                peer = door["to_id"] if door["from_id"] == key else door["from_id"]
                if (
                    segment != door["segment"]
                    and peer in rooms
                    and rooms[peer].boundary.covers(LineString(segment))
                ):
                    changed.append(door["id"])
                    door["segment"] = segment
    return updated, fits, changed
