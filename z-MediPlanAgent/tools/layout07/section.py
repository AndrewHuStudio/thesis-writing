"""Fit a waiting suite at a clinical branch. Solve frontage from area, with two opposed banks."""

from functools import lru_cache
from itertools import groupby
from shapely import box
from tools.layout_network.program import Unsupported
from .units import PRIOR, Unit, partition


@lru_cache(512)
def fit(hall, front, depth):
    # Seek exact (mm) products instead of rounding the two sides of the waiting suite independently.
    width = 2 * depth + 2.4
    total = hall.area + sum(r.area for r in front)
    ideal = total / width
    for delta in range(1300):
        for sign in (1, -1):
            offset = round(ideal + sign * delta / 1000, 3)
            if offset < 3:
                continue
            room_depth = round((total - hall.area) / offset, 3)
            w = round(hall.area / offset, 3)
            aisle = round(w + room_depth - 2 * depth, 3)
            if not 2.2 <= aisle <= 4.4 or abs(w * offset - hall.area) > 0.00499:
                continue
            if front:
                if min(room_depth, offset) < 3 or room_depth >= w:
                    continue
                if front[0].kind == "consultation" and (room_depth < 4.2 or offset / len(front) < 3.35):
                    continue
                if abs(room_depth * round(offset / len(front), 3) - front[0].area) > 0.00499:
                    continue
                if round(round(offset / len(front), 3) * len(front), 3) != offset:
                    continue
            return offset, w, room_depth, aisle
    raise Unsupported("No millimetre frontage respecting clinical and hall areas")


@lru_cache(512)
def section(hall, members, mode, depth):
    """Schedule rows can move onto the waiting interface only if the entire row fits."""
    target = "nurse_station" if mode in ("triage", "team") else "consultation"
    front = []
    if mode in ("triage", "team", "direct"):
        for _, items in groupby(sorted(members, key=lambda r: r.node), lambda r: r.node):
            rows = list(items)
            if rows[0].kind == target:
                front.append(tuple(rows))
    roots = sorted(front, key=lambda v: abs(len(v) - PRIOR["per_hall"])) + [()]
    for chosen in roots:
        try:
            offset, w, d, aisle = fit(hall, chosen, depth)
            break
        except Unsupported:
            continue
    else:
        raise Unsupported("Cannot dock waiting suite")
    local = "branch_" + hall.node
    width = round(w + d, 3)
    shapes = {hall.id: box(0, 0, w, offset)}
    links = [("main", hall.node), (local, hall.node)]
    for i, r in enumerate(chosen):
        shapes[r.id] = box(
            w, round(i * offset / len(chosen), 3), width, round((i + 1) * offset / len(chosen), 3)
        )
        links.append((hall.node, r.node))
    if not chosen:
        mode = "gate"
    leaves = [r for r in members if r not in chosen]
    if not leaves:
        raise Unsupported("No rooms left for the branch")
    banks = partition(tuple(sorted(leaves, key=lambda r: (-r.area, r.id))))

    def position(r):
        if r.kind == "nurse_station":
            return 0
        if r.kind == "consultation":
            return 1
        if r.kind == "toilet" or r.public:
            return 2
        if r.kind == "waste_handling":
            return 5
        return 3

    ends = []
    for i, bank in enumerate(banks):
        y = offset
        x = 0 if i == 0 else round(width - depth, 3)
        if mode == "team" and i == 1:
            # A staff alcove has a verified second portal into triage and no patient transit.
            vestibule = "work_" + hall.node
            y = round(y + 2.1, 3)
            shapes[vestibule] = box(x, offset, width, y)
            links.extend([(local, vestibule), (vestibule, chosen[0].node)])
        for r in sorted(bank, key=lambda r: (position(r), r.node, r.id)):
            span = round(r.area / depth, 3)
            if span < 1.75 or (r.kind == "consultation" and (span < 3.35 or depth < 4.2)):
                raise Unsupported("No usable opening at " + r.id)
            end = round(y + span, 3)
            shapes[r.id] = box(x, y, round(x + depth, 3), end)
            y = end
            links.append((local, r.node))
        ends.append(y)
    shapes[local] = box(depth, offset, round(width - depth, 3), max(ends))
    return Unit(
        hall.node,
        mode,
        depth,
        width,
        max(ends),
        shapes,
        links,
        abs(ends[0] - ends[1]),
        sum(r.kind == "consultation" for r in chosen),
    )
