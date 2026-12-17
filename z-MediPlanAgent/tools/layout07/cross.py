"""Re-cut an entire unit around the usable side of its waiting hall."""

from shapely import box
from tools.layout_network.program import Unsupported
from .units import Unit, partition, front_priority


def transverse(hall, rows, d, aisle, data):
    # Balance BOTH sides of the clinic street, then divide the front at the hall.
    # Addresses the long blind ends measured on terminal-only alternatives.
    sides = partition(tuple(sorted([hall, *rows], key=lambda r: (-r.area, r.id))))
    front, back = sorted(sides, key=lambda side: hall not in side)
    wings = partition(tuple(r for r in front if r != hall))
    left, right = [sorted(side, key=front_priority) for side in wings]
    front = [*reversed(left), hall, *right]

    # Put clinical rooms near the midpoint and staff facilities towards the tips.
    def priority(r):
        return (r.kind != "consultation", *front_priority(r))

    a, b = [], []
    for r in sorted(back, key=priority):
        (a if sum(x.area for x in a) < sum(x.area for x in b) else b).append(r)
    back = [*reversed(a), *b]
    local = "branch_" + hall.group
    shapes = {}
    edges = [("main", hall.node)]
    widths = []
    risk = 0
    for side, bank in enumerate([front, back]):
        x = 0
        y = round(side * (d + aisle), 3)
        for r in bank:
            w = round(r.area / d, 3)
            if w < 1.75 or (r.kind == "consultation" and (w < 3.35 or d < 4.2)):
                raise Unsupported("Short wall in cross unit " + r.id)
            end = round(x + w, 3)
            shapes[r.id] = box(x, y, end, round(y + d, 3))
            edges.append((local, r.node))
            if r.kind == "consultation":
                risk += abs(d / w - data["clinic_aspect"])
            x = end
        widths.append(x)
    w = max(widths)
    if abs(shapes[hall.id].centroid.x - w / 2) > shapes[hall.id].bounds[2] - shapes[hall.id].bounds[0]:
        raise Unsupported("Side hall too far from public contact")
    shapes[local] = box(0, d, w, round(d + aisle, 3))
    return Unit(
        hall.group,
        "cross",
        d,
        w,
        round(2 * d + aisle, 3),
        shapes,
        edges,
        risk + abs(widths[0] - widths[1]),
        0,
    )
