"""Exact planar predicates for surveyed fractions and integer grid millimetres."""
from fractions import Fraction
from itertools import pairwise, product
from math import lcm

Point = tuple[int, int]
Box = tuple[int, int, int, int]
# Axis of travel along the wall, constant coordinate, start, end.
Wall = tuple[int, int, int, int]
SIDES = ("x_min", "x_max", "y_min", "y_max")


def contact_direction(anchor, room, side):
    """Identify a contact by lower room, upper room and axis, whichever side described it."""
    axis, edge = divmod(SIDES.index(side), 2)
    return (anchor, room, axis) if edge else (room, anchor, axis)


def edges(ring):
    return pairwise((*ring, ring[0]))


def cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (p[0] - a[0]) * (b[1] - a[1])


def twice_area(ring):
    return sum(a[0] * b[1] - a[1] * b[0] for a, b in edges(ring))


def on(a, b, p):
    return cross(a, b, p) == 0 and all(min(u, v) <= w <= max(u, v)
                                      for u, v, w in zip(a, b, p))


def simple(ring):
    if len(set(ring)) != len(ring) or not twice_area(ring):
        return False
    for i, (a, b) in enumerate(edges(ring)):
        if on(a, b, ring[i - 1]) or on(ring[i - 1], a, b):
            return False
        for j, (c, d) in enumerate(edges(ring)):
            if j <= i + 1 or (i == 0 and j == len(ring) - 1):
                continue
            if (on(a, b, c) or on(a, b, d) or on(c, d, a) or on(c, d, b)
                    or cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0):
                return False
    return True


def inside(ring, p):
    winding = 0
    for a, b in edges(ring):
        if on(a, b, p):
            return True
        if a[1] <= p[1] < b[1] and cross(a, b, p) > 0:
            winding += 1
        if b[1] <= p[1] < a[1] and cross(a, b, p) < 0:
            winding -= 1
    return winding != 0


def contains_line(ring, a, b):
    """Partition at every boundary intersection, including reflex vertices."""
    if not inside(ring, a) or not inside(ring, b):
        return False
    if a == b:
        return True
    cuts = {0, 1}
    k = int(a[0] == b[0])
    for c, d in edges(ring):
        if on(a, b, c):
            cuts.add(Fraction(c[k] - a[k], b[k] - a[k]))
        if cross(a, b, c) * cross(a, b, d) < 0:
            start, end = cross(c, d, a), cross(c, d, b)
            if start * end < 0:
                cuts.add(Fraction(start, start - end))
    for lo, hi in pairwise(sorted(cuts)):
        t = Fraction(lo + hi, 2)
        if not inside(ring, tuple(x + (y - x) * t for x, y in zip(a, b))):
            return False
    return True


def convex_sign(ring):
    sign = 1 if twice_area(ring) > 0 else -1
    if all(sign * cross(ring[i - 1], a, b) >= 0 for i, (a, b) in enumerate(edges(ring))):
        return sign
    return 0


def contains(ring, polygon):
    # A convex site's half-planes suffice, even when the inner polygon is concave.
    if sign := convex_sign(ring):
        return all(sign * cross(a, b, p) >= 0 for p in polygon for a, b in edges(ring))
    return all(contains_line(ring, a, b) for a, b in edges(polygon))


def box_test(ring):
    """Compile exact supporting lines once for repeated room and column checks."""
    sign = convex_sign(ring)
    if not sign:
        return lambda box: contains(ring, corners(box))
    planes = []
    for (x, y), (u, v) in edges(ring):
        a, b = sign * (y - v), sign * (u - x)
        c = a * x + b * y
        # Clear denominators without shifting the line. The corner minimizing
        # a*x + b*y is the only one needed to test this closed half-plane.
        scale = lcm(a.denominator, b.denominator, c.denominator)
        planes.append((int(a * scale), int(b * scale), int(c * scale),
                       0 if a >= 0 else 2, 1 if b >= 0 else 3))

    def covers(box):
        return all(a * box[i] + b * box[j] >= c for a, b, c, i, j in planes)
    return covers


def corners(box: Box):
    x, y, r, t = box
    return (x, y), (r, y), (r, t), (x, t)


def overlap(a: Box, b: Box):
    return all(max(a[k], b[k]) < min(a[k + 2], b[k + 2]) for k in (0, 1))


def has_void(boxes):
    """Flood the exterior on the exact partition induced by all wall coordinates."""
    xs, ys = (sorted({b[i] for b in boxes for i in (k, k + 2)}) for k in (0, 1))
    width, height = len(xs) - 1, len(ys) - 1
    vacant = set(product(range(width), range(height)))
    for x, y, r, t in boxes:
        vacant.difference_update(product(range(xs.index(x), xs.index(r)), range(ys.index(y), ys.index(t))))
    front = [(x, y) for x, y in vacant if x in (0, width - 1) or y in (0, height - 1)]
    while front:
        x, y = front.pop()
        if (x, y) in vacant:
            vacant.remove((x, y))
            front.extend(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
    return bool(vacant)


def common(a: Box, b: Box) -> Wall | None:
    for k in (0, 1):
        c = 1 - k
        if a[c] == b[c + 2] or b[c] == a[c + 2]:
            start, end = max(a[k], b[k]), min(a[k + 2], b[k + 2])
            if end > start:
                return k, max(a[c], b[c]), start, end
    return None


def walls(box):
    for k in (0, 1):
        for index in (1 - k, 3 - k):
            yield k, box[index], box[k], box[k + 2]


def at(wall, coordinate):
    return (coordinate, wall[1]) if wall[0] == 0 else (wall[1], coordinate)


def intersects(a, b, box):
    """True even for grazing contact with an obstruction."""
    lo, hi = 0, 1
    for k in (0, 1):
        delta = b[k] - a[k]
        if not delta:
            if not box[k] <= a[k] <= box[k + 2]:
                return False
        else:
            u = Fraction(box[k] - a[k], delta)
            v = Fraction(box[k + 2] - a[k], delta)
            lo, hi = max(lo, min(u, v)), min(hi, max(u, v))
    return hi >= lo
