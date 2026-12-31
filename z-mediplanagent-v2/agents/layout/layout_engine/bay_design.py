"""A trial frame precedes room subdivision. Functional demands choose its pitch and internal cuts."""

from itertools import product
from math import ceil, floor

from services.geometry.fabric import metres, footprint
from services.geometry.geometry import box_test, corners
from services.geometry.inputs import require


def axis_lines(bounds, nominal, phase, minimum_piece):
    """Fit a family of proposed bays to a survey without moving the surveyed boundary."""
    low, high = bounds
    lines = [low]
    sections = []
    index = phase
    while lines[-1] < high:
        w = nominal[index % len(nominal)]
        if high - lines[-1] < w:
            # Keep a usable last bay by sharing the residue with the preceding bay.
            if lines[-1] != low and high - lines[-1] < minimum_piece * 2:
                prior = lines.pop()
                sections.pop()
                middle = (lines[-1] + high) // 2
                sections.append(middle - lines[-1])
                lines.append(middle)
            w = high - lines[-1]
        sections.append(w)
        lines.append(lines[-1] + w)
        index += 1
    # Subdivision stations are candidates for partitions, not support points.
    cuts = [lines[0]]
    for width in sections:
        count = max(1, width // minimum_piece)
        start = cuts[-1]
        cuts.extend(start + round(width * i / count) for i in range(1, count + 1))
    return lines, cuts


def design_mesh(problem, spans, phase, min_piece):
    require(
        len(spans) == 2
        and all(v and all(type(n) is int and min_piece <= n <= 10**6 for n in v) for v in spans),
        "bay_proposals",
    )
    require(type(min_piece) is int and min_piece > 0, "partition_spacing")
    axes, cuts = [], []
    pad = (problem.column_size + 1) // 2
    for k, sizes in enumerate(spans):
        survey = [p[k] for p in problem.buildable]
        start, end = ceil(min(survey)) + pad, floor(max(survey)) - pad
        require(0 < end - start <= min_piece * 1500, "axis_extent")
        values = sizes if problem.max_span is None else [min(n, problem.max_span) for n in sizes]
        require(min(values) >= min_piece, "span_domain")
        lines, coords = axis_lines((start, end), values, phase + k, min_piece)
        axes.append(lines)
        cuts.append(dict(enumerate(coords)))
    require(len(cuts[0]) * len(cuts[1]) <= 50_000, "mesh_budget")
    xs, ys = cuts
    boxes = {}
    usable = set()
    contains = box_test(problem.redline)
    for x, y in product(range(len(xs) - 1), range(len(ys) - 1)):
        box = xs[x], ys[y], xs[x + 1], ys[y + 1]
        if contains(box):
            boxes[x, y] = box
            if problem.covers_box(box) and all(
                problem.covers_box(footprint(p, problem.column_size)) for p in corners(box)
            ):
                usable.add((x, y))
    require(usable, "field_capacity")
    unit = round(
        (sum((boxes[p][2] - boxes[p][0]) * (boxes[p][3] - boxes[p][1]) for p in usable) / len(usable))
        ** 0.5
    )
    # Exterior functions may occupy the surveyed apron. These cells can never
    # enter the building domain or extend the structural grid.
    if any(s["kind"] != "courtyard" for s in problem.outdoor):
        for k, coords in enumerate(cuts):
            lo, hi = min(coords), max(coords)
            ground = [p[k] for p in problem.redline]
            lower, upper = ceil(min(ground)), floor(max(ground))
            if lower < coords[lo]:
                coords[lo - 1] = lower
            if upper > coords[hi]:
                coords[hi + 1] = upper
        for x, y in product(range(min(xs), max(xs)), range(min(ys), max(ys))):
            if (x, y) not in boxes:
                box = xs[x], ys[y], xs[x + 1], ys[y + 1]
                if contains(box):
                    boxes[x, y] = box
    return boxes, usable, dict(x=metres(axes[0]), y=metres(axes[1])), unit


def close_perimeter(frame, rooms):
    """Clip unoccupied end bays to the realized facade; leave internal axes in place."""
    result = dict(frame)
    for k, name in enumerate(("x", "y")):
        coords = [p[k] / 1000 for room in rooms.values() for p in room.polygon]
        lo, hi = min(coords), max(coords)
        result[name] = [lo, *(c for c in frame[name] if lo < c < hi), hi]
    return result


def structural_nodes(frame, boxes):
    xlines = {round(v * 1000) for v in frame["x"]}
    ylines = {round(v * 1000) for v in frame["y"]}
    return {(p[0], p[1]) for p in boxes if boxes[p][0] in xlines and boxes[p][1] in ylines}


def size_options(room, goal, boxes, nodes):
    """Return every candidate rectangle satisfying both transverse widths and the area band."""
    xaxis = {i: (x, r) for (i, j), (x, y, r, t) in boxes.items()}
    yaxis = {j: (y, t) for (i, j), (x, y, r, t) in boxes.items()}
    width, depth = goal
    min_area, max_area = ceil(room.minimum), floor(room.maximum)
    minimum = min(min(r - x, t - y) for x, y, r, t in boxes.values())
    out = []
    for i, j in boxes:
        x, y = boxes[i, j][:2]
        for u in range(i, max(xaxis) + 1):
            if u not in xaxis:
                continue
            w = xaxis[u][1] - x
            if w < room.min_side:
                continue
            if w * max(minimum, room.min_side) > max_area:
                break
            for v in range(j, max(yaxis) + 1):
                if v not in yaxis:
                    continue
                h = yaxis[v][1] - y
                if w * h > max_area:
                    break
                if h < room.min_side or w * h < min_area:
                    continue
                if any((a, b) in nodes for a in range(i + 1, u + 1) for b in range(j + 1, v + 1)):
                    continue
                cells = frozenset(product(range(i, u + 1), range(j, v + 1)))
                if not cells <= boxes.keys():
                    continue
                a, b = sorted((w, h))
                error = (
                    abs(a - width) / width
                    + abs(b - depth) / depth
                    + abs(w * h - width * depth) / (width * depth)
                )
                out.append((error, cells))
    return out


def propose_spans(dimensions, lower=6300, upper=8400):
    """Generate structural alternatives from transverse room demands, never room sizes from bays.

    Short spans and double or triple subdivisions are all eligible. Bounds belong to
    the study, not a structural code. The site can further restrict these proposals.
    """
    from collections import Counter

    require(0 < lower <= upper and dimensions, "span_limits")
    candidates = []
    for axis in (0, 1):
        counts = Counter()
        for dims in dimensions:
            dim = dims[axis]
            require(type(dim) is int and dim > 0, "room_goal")
            for n in range(1, upper // dim + 1):
                if lower <= n * dim <= upper:
                    counts[min(upper, max(lower, round(n * dim / 100) * 100))] += 1
        if not counts:
            counts[round((lower + upper) / 2)] = 1
        candidates.append(sorted(counts, key=lambda x: (-counts[x], x)))
    return tuple(candidates)
