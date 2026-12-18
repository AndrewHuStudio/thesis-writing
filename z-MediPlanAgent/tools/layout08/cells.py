"""Cut exact-area rectangles in millimetres. Residual cells are potential passages."""

from dataclasses import dataclass, field
from functools import lru_cache
from itertools import accumulate


from tools.layout_equipment import PROBES


def area(r):
    return round(r.area * 1_000_000)


def total(rows):
    return sum(area(r) for r in rows)


def admissible(r, w, d):
    if abs(w * d - area(r)) > 4999:
        return False
    if r.kind == "consultation":
        return w >= 3350 and d >= 4200
    a, b = min(w, d), max(w, d)
    if a < 2400 or b > a * 2.65:
        return False
    if r.kind in PROBES:
        small, large, *_ = PROBES[r.kind]
        if a < small * 1000 or b < large * 1000:
            return False
    return True


def divide(rows, span):
    """Apportion rounding along cumulative cuts, with both outer vertices pinned."""
    if not rows or span < 2400:
        return
    length = total(rows)
    depth = round(length / span)
    cuts = [0] + [round(x * span / length) for x in accumulate(map(area, rows))]
    if all(admissible(r, b - a, depth) for r, a, b in zip(rows, cuts, cuts[1:])):
        return depth, cuts


@dataclass
class Block:
    width: int
    height: int
    host: str
    # A corridor may be assembled from several rectangular residuals.
    parts: list = field(default_factory=list)
    links: list = field(default_factory=list)
    names: dict = field(default_factory=dict)
    outside: dict = field(default_factory=dict)
    note: dict = field(default_factory=dict)

    def put(self, key, x, y, w, h):
        assert w > 0 and h > 0
        self.parts.append((key, (x, y, x + w, y + h)))

    def suite(self, rows, x, y, split, host, vertical=False):
        depth, cuts = split
        for r, a, b in zip(rows, cuts, cuts[1:]):
            if vertical:
                self.put(r.id, x, y + a, depth, b - a)
            else:
                self.put(r.id, x + a, y, b - a, depth)
            self.links.append((r.node, host))

    def place(self, child, x, y, turn=0):
        """Place a child by its access face. Rotate about its own envelope."""

        def pt(a, b):
            u, v = (
                (a, b),
                (-b + child.height, a),
                (child.width - a, child.height - b),
                (b, child.width - a),
            )[turn]
            return x + u, y + v

        for k, (a, b, c, d) in child.parts:
            u, v = pt(a, b)
            s, t = pt(c, d)
            self.parts.append((k, (min(u, s), min(v, t), max(u, s), max(v, t))))
        self.names.update(child.names)
        self.links.extend(child.links)
        self.links.append((child.host, self.host))
        self.outside.update({k: [pt(*p) for p in line] for k, line in child.outside.items()})

    def entrance(self, anchor, role, x, y, w, h, north):
        key = anchor["id"].split(":")[1]
        self.names[key] = dict(patient="门诊入口", staff="医护入口", logistics="后勤入口")[role]
        self.put(key, x, y, w, h)
        v = y + (h if north else 0)
        self.outside[anchor["id"]] = [(x + w // 2 + i, v) for i in (-900, 900)]
        self.links.append((key, self.host))


@lru_cache(32768)
def recess(width, areas, ends, gap):
    """Solve a terminal cut. Corner rooms can absorb the full depth of the terminal zone."""
    if not areas:
        return
    # d = sum(A)/(W-sum(E)/(gap+d)). Iteration improves the initial depth estimate.
    d = sum(areas) / width
    for _ in range(12):
        span = width - sum(ends) / (gap + d)
        if span < 2400:
            return
        d = sum(areas) / span
    for shift in (0, 1, -1, 2, -2, 3, -3):
        depth = round(d) + shift
        sides = [round(a / (depth + gap)) for a in ends]
        span = width - sum(sides)
        if span > 0 and round(sum(areas) / span) == depth:
            return sides, span


def corner(rows, h, overhang):
    """Partition a rectangle with two adjacent exposed faces (north & east).
    Try both orders of the guillotine cut, then validate the actual exposed face.
    """
    if not rows:
        return (0, []) if not overhang else None
    w = round(total(rows) / h)
    if w < 2400 or w < overhang + 1600:
        return
    for n in range(len(rows), -1, -1):
        north, east = rows[:n], rows[n:]
        for vertical_first in (True, False):
            if vertical_first:
                e = round(total(east) / h)
                if north and w - e <= 0:
                    continue
                t = h if north else 0
            else:
                t = round(total(north) / w)
                if east and h - t <= 0:
                    continue
                e = w if east else 0
            nx = w - e if vertical_first else w
            ey = h if vertical_first else h - t
            top = divide(north, nx) if north else (0, [0])
            side = divide(east, ey) if east else (0, [0])
            if not top or not side or top[0] != t or side[0] != e:
                continue
            rects = []
            for r, x, v in zip(north, top[1], top[1][1:]):
                rects.append((r, x, h - t, v - x, t))
            for r, y, v in zip(east, side[1], side[1][1:]):
                rects.append((r, w - e, y, e, v - y))
            if all(reachable(r, x, y, a, b, w, h, overhang) for r, x, y, a, b in rects):
                return w, rects


def reachable(r, x, y, a, b, w, h, overhang):
    north = max(0, x + a - max(x, overhang)) if y + b == h else 0
    east = b if x + a == w else 0
    if max(east, north) < 1750:
        return False
    if r.kind != "consultation":
        return True
    # expand_faces can reselect a full wall at a two-face contact.
    return (north == a and admissible(r, a, b)) or (east == b and admissible(r, b, a))


def chamber(width, near, far, ends, gap, y, port, rng, host):
    """Form a pocket from actual room contacts, including lateral return rooms and a stem."""
    result = recess(width, tuple(map(area, far)), tuple(area(r) if r else 0 for r in ends), gap)
    if not result:
        return
    (a, b), span = result
    top = divide(far, span)
    if not top:
        return
    d = top[0] + gap
    if any(r and (r.kind == "consultation" or not admissible(r, d, w)) for r, w in zip(ends, (a, b))):
        return
    left, right = near
    passage = a, width - b
    low = 0
    wings = []
    if left or right:
        low = round((total(left) + total(right)) / (width - rng.randint(2350, 3850)))
        if not 2800 <= low <= 15500:
            return
        limits = []
        for j, bank in enumerate(near):
            side = corner(tuple(bank), low, (a, b)[j])
            if side is None:
                return
            extent, rects = side
            limits.append(extent)
            for r, x, z, w, h in rects:
                wings.append((r, width - x - w if j else x, z, w, h))
        u, v = limits[0], width - limits[1]
        passage = u, v
        if min(v, width - b) - max(u, a) < 2200:
            return
    if min(port[1], passage[1]) - max(port[0], passage[0]) < 2150:
        return
    p = Block(width, y + low + d, host)
    for r, x, z, w, h in wings:
        p.put(r.id, x, y + z, w, h)
        p.links.append((host, r.node))
    if low:
        p.put(host, passage[0], y, passage[1] - passage[0], low)
    p.put(host, a, y + low, span, gap)
    p.suite(far, a, y + low + gap, top, host)
    for r, w, x in zip(ends, (a, b), (0, width - b)):
        if r:
            p.put(r.id, x, y + low, w, d)
            p.links.append((host, r.node))
    p.note = dict(
        arms=[len(left), len(right)],
        terminal=len(far),
        returns=[bool(a), bool(b)],
        throat=list(passage),
        width=width,
        height=p.height,
    )
    return p
