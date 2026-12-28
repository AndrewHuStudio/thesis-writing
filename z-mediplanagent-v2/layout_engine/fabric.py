"""Joint wall, support and aperture construction for a trial set of room bounds."""
from itertools import combinations, pairwise
from math import ceil
from fractions import Fraction

from .geometry import at, common, contains_line, corners, has_void, intersects, walls
from .inputs import DOORS

# Prototype clear opening dimensions (mm). They are explicitly pending review.
DOOR_WIDTH = 1000
WINDOW_WIDTH = 800


def metres(values):
    return [v / 1000 for v in values]


def footprint(point, size):
    x, y = point
    r = (size + 1) // 2  # Round the protected half-width outwards to a millimetre.
    return x - r, y - r, x + r, y + r


def supports(problem, boxes):
    """Coordinate shared wall endpoints before subdividing long exterior/interior spans."""
    posts = {p for box in boxes.values() for p in corners(box)}
    span = problem.max_span
    if span:
        for box in boxes.values():
            if min(box[2] - box[0], box[3] - box[1]) > span:
                return None  # Interior posts would need in-room navigability checks.
            for wall in walls(box):
                k, c, low, high = wall
                ticks = sorted(p[k] for p in posts if p[1 - k] == c and low <= p[k] <= high)
                for a, b in pairwise(ticks):
                    count = ceil(Fraction(b - a, span))
                    if count > 256:
                        return None
                    posts.update(at(wall, a + (b - a) * i // count) for i in range(1, count))
    size = problem.column_size
    if any(abs(p[0] - q[0]) < size and abs(p[1] - q[1]) < size
           for p, q in combinations(posts, 2)):
        return None
    if not all(problem.covers_box(footprint(p, size)) for p in posts):
        return None
    return sorted(posts)


def fragments(wall, blockers):
    _, _, low, high = wall
    for start, end in sorted(blockers):
        if end <= low:
            continue
        if start > low:
            yield low, min(high, start)
        low = max(low, end)
        if low >= high:
            return
    if low < high:
        yield low, high


def slots(wall, occupied, columns, width, target=None):
    k, c, _, _ = wall
    blockers = [(p, q) for axis, line, p, q in occupied if axis == k and line == c]
    for post in columns:
        if post[1 - k] <= c <= post[3 - k]:
            blockers.append((post[k] - 1, post[k + 2] + 1))
    for low, high in fragments(wall, blockers):
        if high - low >= width:
            start = (low + high - width) // 2
            if target is not None:
                # Project the door onto its grid. Visibility still starts at the original point.
                start = min(max(round(target[k]) - width // 2, low), high - width)
            yield k, c, start, start + width


def segment(slot):
    return [metres(at(slot, t)) for t in slot[2:]]


def outside_door(entry, boxes, columns, redline, occupied):
    rid, source = entry["room"], entry["source"]
    box = boxes[rid]
    for wall in walls(box):
        k, c, _, _ = wall
        sign = -1 if box[1 - k] == c else 1
        if (source[1 - k] - c) * sign <= 0:
            continue
        for slot in slots(wall, occupied, columns, DOOR_WIDTH, source):
            middle = at(slot, (slot[2] + slot[3]) // 2)
            if any(intersects(source, middle, other) for key, other in boxes.items() if key != rid):
                continue
            if any(intersects(source, middle, post) for post in columns):
                continue
            if contains_line(redline, source, middle):
                yield slot


def build(problem, boxes):
    """Used at branch time and at replay. A new T-junction can invalidate an earlier door."""
    if len(boxes) == len(problem.rooms) and has_void(boxes.values()):
        return None, "unassigned_void"
    posts = supports(problem, boxes)
    if not posts:
        return None, "column_grid"
    columns = [footprint(p, problem.column_size) for p in posts]
    openings = []
    occupied = []
    for link in problem.links:
        a, b, kind = link["a"], link["b"], link["kind"]
        if kind == "indirect" or a not in boxes or b not in boxes:
            continue
        wall = common(boxes[a], boxes[b])
        if not wall:
            return None, "interfaces"
        if kind == "wall":
            continue
        width = DOOR_WIDTH if kind in DOORS else WINDOW_WIDTH
        slot = next(slots(wall, occupied, columns, width), None)
        if slot is None:
            return None, "openings"
        occupied.append(slot)
        openings.append(dict(a=a, b=b, kind=kind, actors=list(link["actors"]), segment=segment(slot)))

    occupied.extend(wall for a, b in combinations(boxes.values(), 2) if (wall := common(a, b)))
    entrances = []
    for entry in problem.entries:
        if entry["room"] not in boxes:
            continue
        slot = next(outside_door(entry, boxes, columns, problem.redline, occupied), None)
        if slot is None:
            return None, "entrances"
        occupied.append(slot)
        entrances.append(dict(id=entry["id"], room=entry["room"], actors=list(entry["actors"]),
                              role=entry["role"], segment=segment(slot)))
    grid = dict(x=metres(sorted({p[0] for p in posts})), y=metres(sorted({p[1] for p in posts})),
                columns=[metres(p) for p in posts], column_size=problem.column_size / 1000)
    rooms = [dict(id=rid, bounds=metres(boxes[rid])) for rid in sorted(boxes)]
    return dict(units="m", rooms=rooms, openings=openings, entrances=entrances, column_grid=grid), None
