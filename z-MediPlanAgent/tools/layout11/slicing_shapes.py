"""Continuous size envelopes for frontage-sharing and passage-separated binary cuts.

Profiles map a frontage at the parent to depth, monotonically. Interpolation
can only consume passage tolerance. Occupied rooms and halls solve the exact
net-area equations when the tree is materialised.
"""

from bisect import bisect_right
from dataclasses import dataclass
from math import log, sqrt

from tools.layout10.doors import COUNTERS
from tools.layout10.partition import corridor


def _sample(a, b):
    return tuple(a + (b - a) * i / 10 for i in range(11))


def _at(x, xs, ys):
    i = min(len(xs) - 2, max(0, bisect_right(xs, x) - 1))
    ratio = (x - xs[i]) / (xs[i + 1] - xs[i])
    return ys[i] + ratio * (ys[i + 1] - ys[i])


def _invert(near, far, value, func):
    for _ in range(36):
        mid = (near + far) / 2
        if func(mid) > value:
            near = mid
        else:
            far = mid
    return (near + far) / 2


@dataclass
class Section:
    kind: str
    front: tuple
    reach: tuple
    t: float
    loss: float
    children: tuple = ()
    rooms: tuple = ()
    area: float = 0
    hall: dict | None = None

    def depth(self, span):
        if self.kind == "row":
            return self.t + self.area / (span - self.t * len(self.rooms))
        if self.kind == "cut":
            return _at(span, self.front, self.reach)
        return _invert(self.reach[-1], self.reach[0], span, self.width)

    def width(self, depth):
        if self.kind == "row":
            return self.t * len(self.rooms) + self.area / (depth - self.t)
        if self.kind == "cut":
            return _at(depth, self.reach[::-1], self.front[::-1])
        a, b = self.children
        if self.kind == "waiting":
            return a.depth(depth) + b.depth(depth) + self.t + self.hall["target"] / (depth - self.t)
        return a.width(depth) + b.width(depth)

    def draw(self, span, point, via, output):
        depth = self.depth(span)

        def rect(x, y, w, h):
            (i, j), (k, l) = point(x, y), point(x + w, y + h)
            return [min(i, k), min(j, l), max(i, k), max(j, l)]

        if self.kind == "row":
            start = 0.0
            for room in self.rooms:
                w = self.t + room["target"] / (depth - self.t)
                output.append(room | {"box": rect(start, 0, w, depth), "via": via})
                start += w
            return
        left, right = self.children
        if self.kind == "join":
            stop = left.width(depth)
            left.draw(stop, point, via, output)
            right.draw(span - stop, lambda u, v: point(stop + u, v), via, output)
            return
        l, r = left.depth(depth), span - right.depth(depth)
        middle = rect(l, 0, r - l, depth)
        if self.hall:
            key = self.hall["id"]
            output.append(self.hall | {"through": True, "box": middle, "via": via})
        else:
            key = f"C-slice-{len(output)}"
            output.append(corridor(key, middle, "分区通廊"))
        left.draw(depth, lambda u, v: point(l - v, u), key, output)
        right.draw(depth, lambda u, v: point(r + v, u), key, output)


def row(rooms, t):
    net = sum(r["target"] for r in rooms)
    lo = max(3.05, max(sqrt(r["target"] / 2.55) for r in rooms))
    hi = min(6.45, min(min(r["target"] / _clear_width(r), sqrt(r["target"] * 2.55)) for r in rooms))
    if lo + 0.15 > hi:
        return
    widths = _sample(t * len(rooms) + net / hi, t * len(rooms) + net / lo)
    reach = tuple(t + net / (w - t * len(rooms)) for w in widths)
    return Section("row", widths, reach, t, max(0, len(rooms) - 4) * 0.1, rooms=rooms, area=net)


def _clear_width(room):
    kind = room["kind"]
    if kind in COUNTERS or kind == "consultation":
        return 2.95
    if kind in {"examination", "imaging", "treatment", "laboratory"}:
        return 2.6
    if kind == "hall":
        return 3.3
    return max(2.3, sqrt(room["target"]) * 0.6)


def combine(a, b, kind, hall=None):
    """Close one dimension at a time. Width functions compose by addition."""
    t = a.t
    if kind == "join":
        lo = max(a.reach[-1], b.reach[-1])
        hi = min(a.reach[0], b.reach[0])
    else:
        lo = max(a.front[0], b.front[0])
        hi = min(a.front[-1], b.front[-1])
    if hall:
        lo = max(lo, t + 3.01 + max(1, hall.get("minimum_seats", 0)) * 0.68)
        hi = min(hi, t + hall["target"] / 3.35)
    if hi - lo < 0.12:
        return
    depths = _sample(lo, hi)[::-1]
    if kind == "join":
        widths = tuple(a.width(d) + b.width(d) for d in depths)
    elif hall:
        widths = tuple(a.depth(d) + b.depth(d) + t + hall["target"] / (d - t) for d in depths)
    else:
        gap = 3.45 if hi > 18 else 3.05
        widths = tuple(a.depth(d) + b.depth(d) + gap for d in depths)
    aspect = abs(log(widths[5] / depths[5]))
    loss = a.loss + b.loss + max(0, aspect - 1) + 0.15 * lo / (hi - lo)
    if kind == "cut":
        loss += 0.11 * depths[5]
    return Section(kind, widths, depths, t, loss, children=(a, b), hall=hall)


def waiting(hall, members, t):
    """Assigned consultation rooms open only to their hall."""
    ordered = sorted(members, key=lambda r: -r["target"])
    rows = [row(ordered[i::2], t) for i in range(2)]
    if all(rows):
        return combine(*rows, "waiting", hall)


def shapes(units, t):
    """Memoised beam over contiguous bundles. Keep several aspect ratios per span."""
    cache = {}
    weights = [0]
    for unit in units:
        weights.append(weights[-1] + sum(r["target"] for r in unit))

    def sub(i, j):
        if (i, j) not in cache:
            cache[i, j] = beam(i, j)
        return cache[i, j]

    def beam(i, j):
        if j - i == 1 and units[i][0].get("served"):
            node = waiting(units[i][0], units[i][1:], t)
            return [node] if node else []
        options = []
        if j - i <= 5 and not any(u[0].get("served") for u in units[i:j]):
            members = tuple(r for unit in units[i:j] for r in unit)
            if len(members) <= 5 and (single := row(members, t)):
                if len(members) <= 3:
                    return [single]
                options.append(single)

        def loss(k):
            fraction = (weights[k] - weights[i]) / (weights[j] - weights[i])
            within = units[k][0]["group"] == units[k - 1][0]["group"]
            return abs(fraction - 0.5) + 0.18 * within

        splits = sorted(range(i + 1, j), key=loss)
        for k in splits[:3]:
            for left in sub(i, k):
                for right in sub(k, j):
                    both = left.kind == right.kind == "row"
                    if not (both and j - i <= 3) and (node := combine(left, right, "cut")):
                        options.append(node)
                    if (
                        (not both or j - i >= 6)
                        and "join" not in (left.kind, right.kind)
                        and (node := combine(left, right, "join"))
                    ):
                        options.append(node)
            if options and j - i >= 14:
                break
        distinct = {}
        for option in sorted(options, key=lambda o: o.loss):
            key = round(3 * log(option.front[5] / option.reach[5]))
            distinct.setdefault(key, option)
            if len(distinct) == 5:
                break
        return list(distinct.values())

    return sub
