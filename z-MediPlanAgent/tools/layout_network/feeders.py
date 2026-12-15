"""Fit two-sided waiting groups between successive fixed obstacles."""

from shapely import box, union_all
from .program import only, Unsupported, snap
from .rails import subset


def split_banks(p, roots, width, height, short):
    """Compare usable depths for every whole-branch split before drawing a single bank."""
    keys = p.seq(roots)
    if len(keys) > 15:
        raise Unsupported("bank exceeds small-group partition bound")
    best = None
    for bits in range(1, 2 ** len(keys) - 1):
        sides = [[], []]
        for i, k in enumerate(keys):
            sides[int(bool(bits & 1 << i))].append(k)
        loss = 0
        depths = []
        for group, span in zip(sides, [height, short]):
            depth = sum(roots[k] for k in group) / span
            depths.append(depth)
            for k in group:
                d = roots[k] / depth
                a, b = sorted([depth, d])
                loss += max(0, b / a - 1.55) ** 2 + max(0, p.d - a) * 2
                if p.spaces[k]["type"] == "consultation":
                    loss += 60 * (d * p.mm < 3350 or depth * p.mm < 4200)
        loss += abs(depths[0] - depths[1]) * 0.08
        if width - sum(depths) < p.d * 1.3:
            continue
        if not best or loss < best[0]:
            best = (loss, sides)
    if not best:
        raise Unsupported("no two-sided clear span")
    return best[1]


def bay(p, k, x, u, top):
    aux = p.near(k) - {p.rear, p.street}
    roots = {j: p.weight(j) for j in p.leaves(k)}
    for a in aux:
        roots[a] = p.A[a] + p.cost(p.leaves(a))
    total = sum(roots.values()) + p.A[k]
    bottom = top + total / (u - x)
    short = bottom
    core = p.near(k, p.K)
    if core:
        a, b, c, d = p.bounds(only(core, "end core"))
        if abs(c - u) > 1e-4 or a <= x:
            raise Unsupported("end core on unexpected face")
        tail = p.d * 1.45
        if bottom < b + tail:
            x = u - (total + tail * (u - a)) / (b + tail - top)
        bottom = b + (total - (b - top) * (u - x)) / (a - x)
        short = b
    surface = box(x, top, u, bottom)
    if core:
        surface = surface - p.cells[next(iter(core))]
    left, right = split_banks(p, roots, u - x, bottom - top, short - top)
    for group, side, end, sign in [(left, x, bottom, 1), (right, u, short, -1)]:
        span = end - top
        # Clamp tiny cubicles to a door face, then recalculate the remaining row depth.
        small = set()
        minimum = p.d * 1.06
        for _ in group:
            depth = sum(roots[j] for j in group if j not in small) / (span - len(small) * minimum)
            more = {j for j in group if roots[j] < depth * minimum}
            if not more - small:
                break
            small |= more
        at = top
        for j in group:
            length = minimum if j in small else roots[j] / depth
            rear = side + sign * roots[j] / length
            rect = box(side, at, rear, at + length)
            if j in aux:
                leaf = only(p.leaves(j), "satellite")
                line = side + sign * p.A[leaf] / length
                p.put(leaf, box(side, at, line, at + length))
                p.put(j, box(line, at, rear, at + length))
            else:
                p.pendant(j, rect, 0, sign < 0)
            surface = snap(surface - snap(rect))
            at += length
    p.put(k, surface)
    return bottom


def feeders(p):
    start = max(p.bounds(k)[3] for k in p.back_cores)
    x, u = p.left, p.right
    taps = [box(a, b, c, start) for a, _, c, b in map(p.bounds, p.back_cores) if b < start]
    end = start + (p.A[p.rear] - sum(g.area for g in taps)) / (u - x)
    p.put(p.rear, union_all([box(x, start, u, end), *taps]))
    blocks = sorted(map(p.bounds, p.back_cores))
    spans = list(zip([x] + [g[2] for g in blocks], [g[0] for g in blocks] + [u]))
    stock = p.leaves(p.rear)
    # Use the available wall rather than a predefined number of rooms per bay.
    inner_y = max(y for a, y in p.shell.exterior.coords if x <= a <= u and y < start)
    for l, r in sorted(spans, key=lambda v: v[1] - v[0]):
        capacity = (r - l) * (start - inner_y)
        use = subset(p, stock, capacity)
        if not use:
            continue
        depth = p.cost(use) / (r - l)
        p.strip(p.seq(use), l, start - depth, start)
        stock -= use
    if stock:
        raise Unsupported("staff rail leaf capacity")
    spans = list(zip([x] + [t.bounds[2] for t in p.voids], [t.bounds[0] for t in p.voids] + [u]))
    pins = {k: only(p.near(k, p.K), "trunk end") for k in p.feeds if p.near(k, p.K)}
    order = p.seq(p.feeds - set(pins))
    p.ends = []
    for l, r in spans:
        fixed = [k for k, j in pins.items() if l < p.cells[j].centroid.x < r]
        k = only(fixed, "pinned") if fixed else order.pop()
        p.ends.append(bay(p, k, l, r, end))
        p.log.append(dict(role="bay", hub=k, span=(l, r), banks_end=p.ends[-1]))
