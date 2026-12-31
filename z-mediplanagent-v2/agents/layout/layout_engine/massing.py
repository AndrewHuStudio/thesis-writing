"""Compose a study envelope from contiguous, buildable runs of frontage.

Blocks are transient search geometry. Neither room partitions nor circulation
boundaries inherit their edges. Explicit outdoor uses are carved downstream.
"""
from collections import defaultdict
from itertools import product
from math import sqrt
from random import Random

from .domains import neighbors, perimeter


def _components(domain, count):
    """Avoid stranding a trial on a small, disconnected portion of the land."""
    if not 0 < count <= len(domain):
        raise ValueError("field_capacity")
    unseen = set(domain)
    while len(unseen) >= count:
        todo = [min(unseen)]
        unseen.remove(todo[0])
        for p in todo:
            for q in neighbors(p):
                if q in unseen:
                    unseen.remove(q)
                    todo.append(q)
        if len(todo) >= count:
            yield set(todo)


def _runs(heights):
    """Maximal continuous spans at each available depth, by increasing station."""
    stack = []
    last = None
    for position in sorted(heights):
        if last is not None and position != last + 1:
            while stack:
                start, depth = stack.pop()
                yield start, last + 1, depth
        start, depth = position, heights[position]
        while stack and stack[-1][1] > depth:
            start, old = stack.pop()
            yield start, position, old
        if not stack or stack[-1][1] < depth:
            stack.append((start, depth))
        last = position
    while stack:
        start, depth = stack.pop()
        yield start, last + 1, depth


def _rectangles(land):
    rows = defaultdict(list)
    for x, y in land:
        rows[y].append(x)
    above = {}
    for y in sorted(rows):
        above = {x: 1 + (above.get(x, 0) if (x, y - 1) in land else 0) for x in rows[y]}
        for a, b, height in _runs(above):
            yield a, y + 1 - height, b, y + 1


def _projections(axes, sources):
    """Project along the normal of a road-facing edge. No outdoor distance score."""
    limits = [(axis[min(axis)][0], axis[max(axis)][1]) for axis in axes]
    for source in sources:
        for tangent, (low, high) in enumerate(limits):
            # Corner approaches outside both spans need an oblique connection.
            # Actual door visibility and outdoor access are checked by arrivals.
            if low < source[tangent] < high:
                yield tangent, source[tangent]


def _starts(segments, low, high, length, preferred, projections):
    """Sample all transitions in how many road axes a continuous face covers."""
    starts = {low, high, round(low + preferred * (high - low))}
    for position in projections:
        # The end points of the projected interval are not interior door positions.
        a, b = low, high + 1
        while a < b:
            mid = (a + b) // 2
            if segments[mid + length - 1][1] > position:
                b = mid
            else:
                a = mid + 1
        if a <= high:
            starts.add(a)
    return sorted(starts)


def _initial(land, count, axes, approaches, fill, rng):
    """Fit a broad first section, exploring different proportions within the slack."""
    extent = [max(axis) - min(axis) + 1 for axis in axes]
    coverage = count / (extent[0] * extent[1])
    scale = sqrt(coverage * fill)
    stretch = scale ** rng.uniform(-1, 1)
    w = min(count, max(1, round(extent[0] * scale * stretch)))
    h = min(count // w, max(1, round(extent[1] * scale / stretch)))
    offsets = rng.random(), rng.random()
    best = None
    for left, bottom, right, top in _rectangles(land):
        width, height = min(right - left, w), min(top - bottom, h)
        if best and width * height < best[0]:
            continue
        starts = []
        for k, (a, b) in enumerate(((left, right - width), (bottom, top - height))):
            positions = (p for axis, p in approaches if axis == k)
            starts.append(_starts(axes[k], a, b, (width, height)[k], offsets[k], positions))
        for x, y in product(*starts):
            spans = (axes[0][x][0], axes[0][x + width - 1][1]), (axes[1][y][0], axes[1][y + height - 1][1])
            aligned = sum(spans[k][0] < projection < spans[k][1] for k, projection in approaches)
            bias = sum(abs(v - min(axis) - (n - size) * offset)
                       for v, axis, n, size, offset in zip((x, y), axes, extent, (width, height), offsets))
            rank = width * height, aligned, -bias, x, y, width, height
            if best is None or rank > best:
                best = rank
    _, _, _, x, y, width, height = best
    return set(product(range(x, x + width), range(y, y + height)))


def _fronts(body, free):
    """Measure uninterrupted land normal to each exposed face of the current union."""
    depths = defaultdict(dict)
    for p in body:
        for q in neighbors(p):
            if q not in free:
                continue
            k = int(p[1] != q[1])
            sign = q[k] - p[k]
            dx, dy = q[0] - p[0], q[1] - p[1]
            d = 1
            while (q[0] + d * dx, q[1] + d * dy) in free:
                d += 1
            depths[k, q[k], sign][q[1 - k]] = d
    for (k, base, sign), profile in sorted(depths.items()):
        for start, stop, depth in _runs(profile):
            yield k, base, sign, start, stop, depth


def _extend(body, free, remaining, axes, approaches, target_area, rng):
    area = sum((axes[0][x][1] - axes[0][x][0]) * (axes[1][y][1] - axes[1][y][0]) for x, y in body)
    best = None
    for k, base, sign, start, stop, depth in _fronts(body, free):
        t = 1 - k
        for width in range(1, min(stop - start, remaining) + 1):
            height = min(depth, remaining // width)
            gain = width * height
            end = base + (height - 1) * sign
            length = axes[k][max(base, end)][1] - axes[k][min(base, end)][0]
            for first in sorted({start, stop - width}):
                a, b = axes[t][first][0], axes[t][first + width - 1][1]
                residual = abs(target_area - area - (b - a) * length) / target_area
                aligned = sum(axis == t and a < p < b for axis, p in approaches)
                # Fill a substantial section before moving to another face.
                # Unequal cuts can meet the cell count yet miss the area budget.
                loss = (remaining - gain) / remaining + residual
                # A final isolated cell on a straight wall forms a spur. Prefer
                # filling a reentrant corner or sharing a wider edge.
                tip = (first, end) if k else (end, first)
                spur = width == 1 and sum(q in body for q in neighbors(tip)) + int(height > 1) < 2
                rank = not spur, -loss, min(width, height), aligned, rng.random()
                if best is None or rank > best[0]:
                    best = rank, k, first, base, width, height, sign
    if best is None:
        raise ValueError("disconnected_site")
    _, k, first, base, width, height, sign = best
    return {((u, base + v * sign) if k else (base + v * sign, u))
            for u in range(first, first + width) for v in range(height)}


def compose(domain, boxes, count, phase, sources):
    """Search one envelope on the trial mesh, reserving explicit courts downstream.

    Count includes any future courtyards. The caller converts the floor budget
    to cells using the mean cell area, so two equally sized patches can have
    different actual areas. Report a failed trial instead of accepting a hole.
    """
    target_area = count * sum((r - x) * (t - y) for x, y, r, t in
                              (boxes[p] for p in domain)) / max(1, len(domain))
    rng = Random(phase)
    best = None
    for land in _components(domain, count):
        axes = tuple({p[k]: (boxes[p][k], boxes[p][k + 2]) for p in land} for k in (0, 1))
        approaches = tuple(_projections(axes, sources))
        extent = (max(axes[0]) - min(axes[0]) + 1) * (max(axes[1]) - min(axes[1]) + 1)
        # Explore proportions within site slack. A full site admits no such freedom.
        initial_share = sqrt(count / extent)
        body = _initial(land, count, axes, approaches, initial_share, rng)
        while len(body) < count:
            body.update(_extend(body, land - body, count - len(body), axes, approaches, target_area, rng))
        if not perimeter(body, boxes.__getitem__):
            continue
        aligned = sum(any(axes[k][p[k]][0] <= v <= axes[k][p[k]][1] for p in body)
                      for k, v in approaches)
        if best is None or aligned > best[0]:
            best = aligned, body
    if best is None:
        raise ValueError("field_outline")
    return best[1]
