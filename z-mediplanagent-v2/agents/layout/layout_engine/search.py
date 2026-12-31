"""Budgeted contact search. Failure to find a placement is never an impossibility proof."""
from collections import Counter
from itertools import combinations, product
from math import ceil, floor, isqrt

from services.geometry.fabric import DOOR_WIDTH, WINDOW_WIDTH, build, fragments
from services.geometry.geometry import SIDES, common, overlap
from services.geometry.inputs import DOORS


ATTEMPTS = 6000
# build() checks pairs of rooms and supports. Bound cumulative quadratic work
# by the former worst case (6,000 trials with 100 rooms), not a room count.
WORK_LIMIT = ATTEMPTS * 100**2
FIRST_WIDTH = 32


def can_descend(count):
    return count * (count + 1) * (2 * count + 1) // 6 <= WORK_LIMIT


def dimensions(room, extent, neighbors, span, required, *, compact=False):
    """Explore area band, adjacent wall lengths and rotated alternatives in millimetres."""
    low, high = ceil(room.minimum), int(room.maximum)
    if low > high:
        return
    # Joining separated interfaces can require spanning the gap and part of
    # each face. Try those breakpoints before sampling independent lengths.
    for (a, first), (b, second) in combinations(required.items(), 2):
        for k in (0, 1):
            gap = max(a[k], b[k]) - min(a[k + 2], b[k + 2])
            if gap < 0:
                continue
            for length in (gap + first + second, gap + first, gap + second, gap):
                if not 0 < length <= extent[k]:
                    continue
                start = (low + length - 1) // length
                last = min(high // length, extent[1 - k])
                if start <= last:
                    depth = (start + last) // 2
                    if span is None or min(length, depth) <= span:
                        yield (length, depth) if k == 0 else (depth, length)
    # Existing contact walls can reuse end supports. Keep the other dimension
    # only inside the new room's band, otherwise clip to a legal endpoint.
    for x, y, right, top in neighbors:
        for k, (length, depth) in enumerate(((right - x, top - y), (top - y, right - x))):
            start, last = (low + length - 1) // length, high // length
            if start <= last:
                adjusted = min(last, max(start, depth))
                if adjusted <= extent[1 - k] and (span is None or min(length, adjusted) <= span):
                    yield (length, adjusted) if k == 0 else (adjusted, length)

    lengths = {distance for box in neighbors for distance in (box[2] - box[0], box[3] - box[1])}
    lengths.update(extent)
    if room.min_side:
        lengths.add(room.min_side)
    if span:
        lengths.add(span)
    target = low if compact else (low + high) // 2
    lengths.update((isqrt(low), isqrt(high), isqrt(target), isqrt(target) + 1))
    step = 100  # Additional 0.1 m probes. Non-grid witnesses are also considered.
    lengths.update(range(step, min(max(extent), 256_000) + 1, step))
    for width in sorted(lengths, key=lambda v: (abs(v * v - target), v)):
        if width <= 0:
            continue
        start, last = (low + width - 1) // width, high // width
        if start > last:
            continue
        for height in dict.fromkeys((min(last, max(start, target // width)), start, last)):
            for w, h in ((width, height), (height, width)):
                if w <= extent[0] and h <= extent[1] and (span is None or min(w, h) <= span):
                    yield w, h


def constrained_origins(k, base, length, depth, ranges, contacts):
    """A second required wall either narrows the slide or pins an end coordinate."""
    c = 1 - k
    for other, minimum in contacts.items():
        if base == other[c + 2] or base + depth == other[c]:
            if min(length, other[k + 2] - other[k]) < minimum:
                return []
            low = other[k] + minimum - length
            high = other[k + 2] - minimum
            ranges = [(max(a, low), min(b, high)) for a, b in ranges if a <= high and low <= b]
        elif min(base + depth, other[c + 2]) - max(base, other[c]) >= minimum:
            choices = (other[k + 2], other[k] - length)
            ranges = [(x, x) for x in choices if any(a <= x <= b for a, b in ranges)]
        else:
            return []
        if not ranges:
            return []
    return ranges


def contacts(w, h, anchor, boxes, bounds, padding, required):
    """Subtract projected obstacles from the origin interval along each contact.

    A blocking span (p, q) excludes integer slide origins p - length + 1
    through q - 1. At either endpoint mere wall contact remains legal.
    """
    slides = []
    for k in (0, 1):
        c = 1 - k
        length, depth = (w, h) if k == 0 else (h, w)
        start, end = anchor[k], anchor[k + 2]
        lo = max(bounds[k] + padding, start + 1 - length)
        hi = min(bounds[k + 2] - padding - length, end - 1)
        if lo > hi:
            continue
        for base in (anchor[c + 2], anchor[c] - depth):
            if base < bounds[c] + padding or base + depth > bounds[c + 2] - padding:
                continue
            blocked = [(b[k] - length + 1, b[k + 2]) for b in boxes
                       if b[c] < base + depth and b[c + 2] > base]
            ranges = [(a, b - 1) for a, b in fragments((k, base, lo, hi + 1), blocked)]
            for left, right in constrained_origins(k, base, length, depth, ranges, required):
                offsets = (start, end - length, (start + end - length) // 2,
                           start - length // 2, end - length // 2, left, right, (left + right) // 2)
                for order, x in enumerate(offsets):
                    if left <= x <= right:
                        slides.append((order, (x, base) if k == 0 else (base, x)))
    for _, origin in sorted(slides, key=lambda item: item[0]):
        yield origin


def positions(width, height, bounds, anchors, padding, boxes, required):
    if not anchors:
        x, y, right, top = bounds
        xs = ((x + right - width) // 2, x + padding, right - width - padding)
        ys = ((y + top - height) // 2, y + padding, top - height - padding)
        yield from product(xs, ys)
        return
    for anchor in anchors:
        yield from contacts(width, height, anchor, boxes, bounds, padding, required)


def aligned_origins(origins, anchors, size, extent):
    """Match both ends of a contact first. The broad pass keeps all sliding origins."""
    ranked = {}
    for point in origins:
        for box in anchors:
            for k in (0, 1):
                c = 1 - k
                if point[c] != box[c+2] and point[c] + size[c] != box[c]:
                    continue
                if point[k] == box[k] and point[k] + size[k] == box[k+2]:
                    ranked[point] = max(ranked.get(point, 0), extent[c])
    return sorted(ranked, key=ranked.get, reverse=True)


def approach_origin(entry, size, bounds, padding):
    return tuple(min(bounds[k+2] - size[k] - padding,
                     max(bounds[k] + padding, round(entry["source"][k]) - size[k] // 2))
                 for k in (0, 1))


def _frontier(rid, boxes, required):
    """Sample wall occupancy at one branch only. Contact is not clear opening width."""
    anchors = []
    for anchor, box in boxes.items():
        if box not in required:
            continue
        occupied = []
        for other, neighbor in boxes.items():
            wall = common(box, neighbor)
            if wall is not None:
                k, coordinate, start, end = wall
                axis = 1 - k
                side = SIDES[2 * axis + int(box[axis + 2] == coordinate)]
                occupied.append([other, side, end - start])
        anchors.append(dict(anchor=anchor, min_mm=required[box], occupied=occupied[:3]))
        if len(anchors) == 2:
            break
    return dict(next_room=rid, anchors=anchors, rejected=Counter())


def search(problem, measurements, *, attempt_limit=ATTEMPTS, decisions=()):
    adjacent = {rid: set() for rid in problem.rooms}
    approaches = Counter(entry["room"] for entry in problem.entries)
    widths = Counter()
    for link in problem.links:
        if link["kind"] != "indirect":
            a, b = link["a"], link["b"]
            adjacent[a].add(b)
            adjacent[b].add(a)
            if link["kind"] != "wall":
                widths[frozenset((a, b))] += DOOR_WIDTH if link["kind"] in DOORS else WINDOW_WIDTH
    sides = {rid: [] for rid in problem.rooms}
    for lower, upper, axis in decisions:
        sides[lower].append((axis + 2, upper, axis))
        sides[upper].append((axis, lower, axis + 2))
    xs, ys = zip(*problem.buildable)
    # Inward bounds restrict the grid only. Test every trial against the survey.
    bounds = ceil(min(xs)), ceil(min(ys)), floor(max(xs)), floor(max(ys))
    padding = (problem.column_size + 1) // 2
    extent = tuple(bounds[i + 2] - bounds[i] - 2 * padding for i in (0, 1))
    boxes = {}
    rank = {rid: i for i, rid in enumerate(problem.rooms)}
    counts = Counter()
    failed_entries, empty_by_room = Counter(), Counter()
    probed = set()
    frontier, frontier_depth = None, -1
    measurements.update(attempts=0, attempt_limit=attempt_limit, rejected=counts,
                        deepest_placed=0, dimension_probes=0, work=0, work_limit=WORK_LIMIT)

    def place(limit, deadline, align=False):
        nonlocal truncated, frontier, frontier_depth
        placed = {rid: i for i, rid in enumerate(boxes)} if align else None

        def priority(rid):
            # An unplaced exterior door can lose both its approach and its last
            # available wall while the search expands unconstrained branches.
            neighbors = adjacent[rid] & boxes.keys()
            bound = len(neighbors)
            if align:
                # Close multi-contact constraints first, then expand the oldest
                # open boundary before a single branch occupies the whole site.
                if not boxes:
                    return -approaches[rid], -len(adjacent[rid]), rank[rid]
                first = min((placed[n] for n in neighbors), default=len(boxes))
                return -bound, first, -len(adjacent[rid]), rank[rid]
            return (-bound, -approaches[rid], bound < len(adjacent[rid]), -len(adjacent[rid]),
                    -problem.rooms[rid].minimum, rank[rid])

        rid = min(problem.rooms.keys() - boxes.keys(), key=priority)
        fixed = [(edge, boxes[other][opposite]) for edge, other, opposite in sides[rid] if other in boxes]
        required = {}
        for key in sorted(adjacent[rid] & boxes.keys(), key=rank.get):
            width = widths[frozenset((rid, key))]
            required[boxes[key]] = width + 2 * (padding + 1) if width else 1
        # Keep the first branch at the greatest depth reached. Later backtracking
        # must not mix a shallower failure into this branch's evidence.
        sample = None
        if len(boxes) > frontier_depth:
            frontier_depth = len(boxes)
            frontier = sample = _frontier(rid, boxes, required)

        def reject(reason):
            counts[reason] += 1
            if sample is not None:
                sample["rejected"][reason] += 1

        anchors = list(required) or list(boxes.values())
        sizes = set()
        seen = set()
        empty = 0
        for w, h in dimensions(problem.rooms[rid], extent, anchors, problem.max_span, required,
                               compact=not align and limit > FIRST_WIDTH):
            if min(w, h) < problem.rooms[rid].min_side:
                continue
            if measurements["attempts"] >= deadline or len(seen) + empty >= limit:
                truncated = True
                return None
            if (w, h) in sizes:
                continue
            probed.add(rid)
            sizes.add((w, h))
            measurements["dimension_probes"] += 1
            before = measurements["attempts"]
            origins = positions(w, h, bounds, anchors, padding, boxes.values(), required)
            if align:
                if anchors:
                    origins = aligned_origins(origins, anchors, (w, h), extent)
                else:
                    origins = (approach_origin(e, (w, h), bounds, padding)
                               for e in problem.entries if e["room"] == rid)
            for x, y in origins:
                if measurements["attempts"] >= deadline:
                    truncated = True
                    return None
                box = x, y, x + w, y + h
                if fixed and any(box[edge] != value for edge, value in fixed):
                    continue
                if box in seen:
                    continue
                if len(seen) + empty >= limit:
                    truncated = True
                    return None
                seen.add(box)
                measurements["attempts"] += 1
                if any(not common(box, other) for other in required):
                    reject("interfaces")
                    continue
                if any(overlap(box, other) for other in boxes.values()):
                    reject("overlap")
                    continue
                if not problem.covers_box(box):
                    reject("site_boundary")
                    continue
                work = (len(boxes) + 1) ** 2
                if measurements["work"] + work > WORK_LIMIT:
                    measurements["work_exhausted"] = True
                    return None
                measurements["work"] += work
                boxes[rid] = box
                geometry, issue = build(problem, boxes, failed_entries=failed_entries)
                if issue:
                    reject(issue)
                    measurements["last_conflict"] = dict(check=issue, room=rid,
                                                         related_rooms=sorted(adjacent[rid] & boxes.keys()))
                    del boxes[rid]
                    continue
                measurements["deepest_placed"] = max(measurements["deepest_placed"], len(boxes))
                if len(boxes) == len(problem.rooms):
                    measurements.pop("last_conflict", None)
                    return geometry
                # Reserve one probe per outstanding room and progressively
                # widen the extra work allowed before revisiting this choice.
                remaining = len(problem.rooms) - len(boxes)
                branch_end = min(deadline, measurements["attempts"] + remaining + limit)
                if result := place(limit, branch_end, align):
                    return result
                del boxes[rid]
                if measurements.get("work_exhausted"):
                    return None
            # Propagation may eliminate every position for a dimension pair.
            # Charge the empty domain too, so it cannot hide unbounded work.
            if measurements["attempts"] == before:
                measurements["attempts"] += 1
                reject("empty_domain")
                empty_by_room[rid] += 1
                empty += 1
            if align and len(sizes) >= 2:
                return None
        return None

    if min(extent) <= 0:
        counts["column_grid"] += 1
        return None
    # In a connected graph an edge count at least as large as the vertex
    # count implies a cycle. Give closure a first pass, sharing the same budget.
    edges = sum(map(len, adjacent.values())) // 2
    if edges >= len(problem.rooms):
        truncated = False
        # Allow the first two distinct sizes at each frontier (a different
        # orientation can align the neighbour). Pool the four face trials per
        # room so an early backtrack can revisit another side of a long cycle.
        probes = min(4 * len(problem.rooms), attempt_limit)
        result = place(probes, probes, align=True)
        measurements["aligned_attempts"] = measurements["attempts"]
        if result:
            return result
    # Widen branch probes progressively to let a conflict revise earlier rooms.
    # An exhausted probe budget never rules out less common dimensions.
    limit = FIRST_WIDTH
    while measurements["attempts"] < attempt_limit and not measurements.get("work_exhausted"):
        truncated = False
        result = place(limit, attempt_limit)
        if result:
            return result
        if not truncated:
            break
        limit *= 4
    if frontier is not None:
        frontier["rejected"] = dict(frontier["rejected"])
        measurements["frontier"] = frontier
        missing = [rid for rid in problem.rooms if rid not in probed]
        measurements["unprobed"] = dict(count=len(missing), sample=missing[:4])
    if failed_entries:
        measurements["failed_entries"] = [dict(entry=e, room=r, count=n)
                                          for (e, r), n in failed_entries.most_common(3)]
    if empty_by_room:
        measurements["empty_by_room"] = dict(empty_by_room.most_common(3))
    return None
