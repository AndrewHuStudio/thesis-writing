"""Repartition an adjacent pair of service areas in an approved drawing.

A face serving several rooms may subdivide, turn or end. These are alternative
initial boundaries only; the shared-wall model can move all of them.
"""

from math import sqrt, log, exp
from random import Random
from statistics import median

from shapely import box, union_all
from partition import cut, size, parts, shared, schedule


def faces(b):
    (hub,) = [
        h
        for h, group in b["graph"].items()
        if group and all(b["rooms"][k]["kind"] == "consultation" for k in group)
    ]
    (public,) = [h for h, t, m in b["links"] if t == hub and m == "public"]
    (team,) = [h for h, t, m in b["links"] if t == hub and m == "controlled"]
    (neighbour,) = [t for h, t, m in b["links"] if h == public and t != hub and m == "public"]
    return hub, public, team, neighbour


def envelope(p, group):
    return union_all([box(*r) for k in group for r in p[k]])


def frontage(r, side, keys, aim):
    remaining = r
    f = 1 - side % 2
    area = sum(aim[k] for k in keys)
    result = {}
    for k in keys[:-1]:
        length = (remaining[f + 2] - remaining[f]) * aim[k] / area
        v, remaining = cut(remaining, f, length)
        result[k] = [v]
        area -= aim[k]
    result[keys[-1]] = [remaining]
    return result


def grow(r, side, keys, aim, rng, unit, load, root=False):
    """Recursive subdivision from any receiving edge, with variable depth.

    At an exposed edge we may give the rooms direct access, divide the
    available frontage, or continue access inwards. The original graph
    requires rooms to open on the clinical circulation space.
    """
    n = len(keys)
    j = side % 2
    f = 1 - j
    depth = r[j + 2] - r[j]
    length = r[f + 2] - r[f]
    total = sum(aim[k] for k in keys)
    if not n or min(depth, length) < 0.47 * unit or size(r) < 0.70 * total:
        return None
    if not root:
        ratio = depth * n / length
        if n == 1 or (ratio < 2.05 and (depth < 1.4 * unit or rng.random() < 0.65)):
            if ratio > 2.45 or ratio < 0.39:
                return None
            return frontage(r, side, keys, aim), []
        if length > 1.55 * unit and rng.random() < 0.47:
            m = rng.randint(1, n - 1)
            a, b = cut(r, f, length * sum(aim[k] for k in keys[:m]) / total)
            left = grow(a, side, keys[:m], aim, rng, unit, load)
            if not left:
                return None
            right = grow(b, side, keys[m:], aim, rng, unit, load)
            if not right:
                return None
            return left[0] | right[0], left[1] + right[1]
    if n < 2:
        return None
    # Allocate circulation from traffic and local room scale. All wall
    # positions and the width remain variables in the joint refinement.
    reach = unit * (0.49 + 0.17 * sqrt(n / load)) * rng.uniform(0.96, 1.11)
    if length < reach + 0.5 * unit:
        return None
    cap = {}
    if depth > 1.6 * unit and rng.random() < 0.32:
        m = max(1, round(length / unit))
        if n - m >= 2:
            end, r = cut(r, (side + 2) % 4, sum(aim[k] for k in keys[-m:]) / length)
            cap = frontage(end, side, keys[-m:], aim)
            keys = keys[:-m]
            n = len(keys)
            total = sum(aim[k] for k in keys)
            depth = r[j + 2] - r[j]
    opts = []
    for m in range(n + 1):
        left = sum(aim[k] for k in keys[:m])
        d = (length - reach) * left / total
        penalty = 0
        for count, t in ((m, d), (n - m, length - reach - d)):
            if not count:
                continue
            if min(depth, t) < unit * 0.55 or depth * t < count * unit**2 * 0.52:
                break
            penalty += min(abs(log(t / unit)), abs(log(depth / unit)))
        else:
            opts.append((penalty + rng.expovariate(1.7), m, d))
    if not opts:
        return None
    _, m, d = min(opts)
    lane, tail = cut(r, f, d + reach) if m < n else (r, None)
    head, lane = cut(lane, f, d) if m else (None, lane)
    info = cap
    paths = [lane]
    for region, face, group in ((head, f + 2, keys[:m]), (tail, f, keys[m:])):
        if not group:
            continue
        branch = grow(region, face, group, aim, rng, unit, load)
        if not branch:
            return None
        info.update(branch[0])
        paths.extend(branch[1])
    return info, paths


def scatter(brief, reference, seed, draws):
    """Move the common boundary of the two areas facing the current hall."""
    rng = Random(seed)
    hub, hall, team, other = faces(brief)
    aim, _ = schedule(brief)
    group = brief["graph"][hub]
    unit = median(sqrt(aim[k]) for k in group)
    p = reference["parts"]
    clinic = envelope(p, group + [hub])
    gallery = envelope(p, brief["graph"][other] + [other])
    window = clinic.union(gallery)
    # This revision works in the local frame of the selected contact.
    if not window.equals(box(*window.bounds)):
        raise ValueError("Selection must tile its reallocation window")
    x, y, x1, y1 = window.bounds
    footprint = sum(aim[k] for k in group)
    for i in range(draws):
        shape = exp(rng.uniform(-0.48, 0.85))
        area = footprint * rng.uniform(1.26, 1.55)
        width = min(x1 - x, sqrt(area * shape))
        height = area / width
        if y1 - y - height < unit:
            continue
        if x1 - x - width < unit:
            width = x1 - x
            height = area / width
        rect = (x, y, round(x + width, 1), round(y + height, 1))
        if rect[2] > x1:
            continue
        order = rng.sample(group, len(group))
        edge = rng.randrange(4)
        network = grow(rect, edge, order, aim, rng, unit, len(group), True)
        if network is None:
            continue
        rooms, lanes = network
        if any(shared(lanes, p[h]) < unit * 0.40 for h in (hall, team)):
            continue
        # All rectilinear proposals share the same adjustable reference grid.
        cost = 0
        for k, rr in rooms.items():
            a, b, c, d = rr[0]
            ratio = (c - a) / (d - b)
            if max(ratio, 1 / ratio) > 2.55:
                break
            cost += log(ratio) ** 2 + 4 * log(size(rr[0]) / aim[k]) ** 2
        else:
            yield cost, rect, {**rooms, hub: lanes}, window.bounds


def completion(brief, p, rect, window, rng, attempts):
    hub, hall, team, other = faces(brief)
    aim, u = schedule(brief)
    members = brief["graph"][other]
    x, y, x1, y1 = window
    # Either continuation of a new shared face can divide the remaining L.
    if rect[2] == x1:
        regions = [(x, rect[3], x1, y1)]
    elif rng.random() < 0.5:
        regions = [(x, rect[3], x1, y1), (rect[2], y, x1, rect[3])]
    else:
        regions = [(x, rect[3], rect[2], y1), (rect[2], y, x1, y1)]
    factor = sum(size(r) for r in regions) / sum(aim[k] for k in members + [other])
    loads = {k: aim[k] * factor for k in members}
    for _ in range(attempts):
        keys = rng.sample(members, len(members))

        result = {}
        passages = []
        for n, r in enumerate(regions):
            if n < len(regions) - 1:
                m = rng.randrange(1, len(keys))
                group, keys = keys[:m], keys[m:]
            else:
                group = keys
            if sum(loads[k] for k in group) > size(r) - u * 0.4 * min(r[2] - r[0], r[3] - r[1]):
                break
            peers = [v for v in regions if v != r]
            if n == 0:
                peers += p[hall]
            z = parts(r, group, loads, rng, u * 0.49, peers, window, None)
            if not z:
                break
            boxes, poly = z
            if n and shared(passages, poly) < u * 0.47:
                break
            if any(min(b[2] - b[0], b[3] - b[1]) < u * 0.38 for b in poly):
                break
            passages.extend(poly)
            result.update({k: [v] for k, v in boxes.items()})
        else:
            g = union_all([box(*v) for v in passages])
            if g.geom_type != "Polygon" or g.buffer(-0.2 * u, join_style="mitre").geom_type != "Polygon":
                continue
            loss = g.length / sqrt(g.area) + sum(
                log((r[0][2] - r[0][0]) / (r[0][3] - r[0][1])) ** 2 for r in result.values()
            )
            yield loss, {**result, other: passages}


def contacts(plan, hub, group):
    """Return the best receiving wall of each room before opening placement."""
    from layout_engine.traffic_review import touching

    walls = []
    for k in group:
        opts = [d for pair, d in touching(plan[k], plan[hub])]
        if not opts:
            return []
        j, z, a, b = max(opts, key=lambda t: t[3] - t[2])
        walls.append((j, z, round(b - a, 4)))
    return walls


def priority(entry, b, ref):
    from collections import Counter

    hub, hall, team, other = faces(b)
    price, rect, trial, window = entry
    rooms = b["graph"][hub]
    walls = contacts(trial, hub, rooms)
    if not walls or min(t for _, _, t in walls) < 2.8:
        return 1e5
    counts = Counter((axis, z) for axis, z, _ in walls)
    continuity = union_all([box(*r) for r in trial[hub]])
    if (
        continuity.geom_type != "Polygon"
        or continuity.buffer(-1.95, join_style="mitre").geom_type != "Polygon"
    ):
        return 1e5
    # Short, balanced walks and low congestion on the same service face.
    joint = continuity.boundary.intersection(envelope(ref, [hall]))
    reach = max(joint.distance(box(*trial[k][0]).centroid) for k in rooms)
    return (
        price / len(rooms)
        + reach / sqrt(size(rect))
        + sum(t * t for t in counts.values()) / len(rooms) ** 2 * 3
        + continuity.area / size(rect) * 2
    )


def prepare(brief, reference, entries, seed, tries):
    hub, hall, team, other = faces(brief)
    ref = reference["parts"]
    rng = Random(seed)
    for i, trial in enumerate(entries):
        price, rect, rooms, window = trial
        variations = list(completion(brief, ref, rect, window, rng, tries))
        if not variations:
            continue
        _, info = min(variations, key=lambda z: z[0])
        result = {**ref, **rooms, **info}
        yield i, dict(
            plate=reference["plate"],
            parts=result,
            grid=reference["grid"],
            zones={h: envelope(ref, g + [h]).bounds for h, g in brief["graph"].items()},
        )


def consolidate(plan, design):
    """Propose a common line where neighbouring bays are almost collinear.

    Only consecutive parallel faces meeting at a corner are paired. The
    subsequent solve and independent check reject a lost contact or overlap.
    """
    import networkx as nx
    from copy import deepcopy

    result = deepcopy(plan["parts"])
    cells = [r for rr in result.values() for r in rr]
    tolerance = design["wall"] * 3 / design["metres_per_unit"]
    for j in (0, 1):
        f = 1 - j
        graph = nx.Graph()
        for i, r in enumerate(cells):
            for k, v in enumerate(cells[:i]):
                for a in (j, j + 2):
                    if abs(r[a] - v[a]) > tolerance:
                        continue
                    if r[f] == v[f + 2] or r[f + 2] == v[f]:
                        graph.add_edge(r[a], v[a])
        for group in nx.connected_components(graph):
            if len(group) < 2 or max(group) - min(group) > 2 * tolerance:
                continue
            if min(group) == 0 or max(group) == plan["plate"][j + 2]:
                continue
            tally = {z: sum(r[f + 2] - r[f] for r in cells if z in (r[j], r[j + 2])) for z in group}
            common = max(sorted(group), key=tally.get)
            if any(r[j] in group and r[j + 2] in group for r in cells):
                continue
            for r in cells:
                for index in (j, j + 2):
                    if r[index] in group:
                        r[index] = common
    return result


def straighten(brief, p, zone):
    """Test removing a return around an exterior corner by sharing a face.

    Only bays already on the outside and contiguous with the selected
    facade are eligible. This proposal is optional and never changes access.
    """
    from copy import deepcopy
    from shapely import get_coordinates, get_parts
    from partition import span

    occupied = p["parts"]
    keys = brief["graph"][zone]
    hull = envelope(occupied, keys + [zone])
    outside = p["plate"]
    aim, _ = schedule(brief)
    for side in range(4):
        j = side % 2
        f = 1 - j
        adjacent = [k for k in keys if occupied[k][0][side] == outside[side]]
        if len(adjacent) < 2:
            continue
        if envelope(occupied, adjacent).geom_type != "Polygon":
            continue
        extra = [
            k
            for k in keys
            if k not in adjacent
            and any(occupied[k][0][s] == outside[s] for s in (f, f + 2))
            and any(span(occupied[k][0], occupied[z][0]) for z in adjacent)
        ]
        if not extra:
            continue
        group = adjacent + extra
        group.sort(key=lambda k: occupied[k][0][f] + occupied[k][0][f + 2])
        window = list(envelope(occupied, group).bounds)
        length = window[f + 2] - window[f]
        depth = sum(size(occupied[k][0]) for k in group) / length
        band, _ = cut(window, side, round(depth, 1))
        rooms = frontage(band, side, group, aim)
        if not hull.covers(box(*band)):
            continue
        cells = deepcopy(occupied)
        cells.update(rooms)
        solids = envelope(cells, keys)
        if abs(solids.area - sum(size(cells[k][0]) for k in keys)) > 1e-5:
            continue
        rest = hull.difference(solids)
        if rest.geom_type != "Polygon":
            continue
        if any(not rest.intersection(box(*cells[k][0])).length for k in keys):
            continue
        # Rebuild the actual orthogonal polygon as maximal horizontal spans.
        cuts = sorted(set(y for x, y in get_coordinates(rest)))
        pieces = []
        for low, high in zip(cuts, cuts[1:]):
            for part in get_parts(rest.intersection(box(outside[0], low, outside[2], high))):
                if not part.area:
                    continue
                if abs(box(*part.bounds).area - part.area) > 1e-6:
                    raise ValueError("non-orthogonal cut")
                start, end = part.bounds[0], part.bounds[2]
                prev = next((r for r in pieces if r[0] == start and r[2] == end and r[3] == low), None)
                if prev:
                    prev[3] = high
                else:
                    pieces.append(list(part.bounds))
        cells[zone] = pieces
        yield cells
