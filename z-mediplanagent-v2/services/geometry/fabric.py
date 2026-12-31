"""Joint wall, support and aperture construction for a trial set of room bounds."""
from itertools import combinations, pairwise
from math import ceil
from fractions import Fraction

from .geometry import at, common, contains_line, corners, has_void, intersects, walls
from .inputs import DOORS

# Prototype clear opening dimensions (mm). They are explicitly pending review.
DOOR_WIDTH = 1000
WINDOW_WIDTH = 800


def opening_lengths(problem):
    """A continuous opening must fit between the protected endpoints of a real common wall."""
    spans = {}
    margin = 2 * ((problem.column_size+1)//2 + 1)
    for link in problem.links:
        kind = link["kind"]
        if kind in DOORS or kind == "window":
            pair = frozenset((link["a"], link["b"]))
            width = DOOR_WIDTH if kind in DOORS else WINDOW_WIDTH
            spans[pair] = max(spans.get(pair, 0), width+margin)
    return spans


def metres(values):
    return [v / 1000 for v in values]


def footprint(point, size):
    x, y = point
    r = (size + 1) // 2  # Round the protected half-width outwards to a millimetre.
    return x - r, y - r, x + r, y + r


def supports(problem, boxes):
    """Coordinate shared wall endpoints before subdividing long exterior/interior spans."""
    posts = {p for box in boxes.values() for p in corners(box)}
    if problem.max_span and any(min(r-x, t-y) > problem.max_span for x, y, r, t in boxes.values()):
        return None  # Interior posts would need in-room navigability checks.
    return wall_supports(problem, posts, (w for box in boxes.values() for w in walls(box)))


def wall_supports(problem, posts, segments, *, bias=0, wall_span=None):
    span = problem.max_span
    if wall_span is not None:
        span = min(span,wall_span) if span else wall_span
    if span:
        for wall in segments:
            k, c, low, high = wall
            ticks = sorted(p[k] for p in posts if p[1 - k] == c and low <= p[k] <= high)
            for a, b in pairwise(ticks):
                count = ceil(Fraction(b - a, span))
                if count > 256:
                    return None
                for i in range(1, count):
                    x = a + (b-a) * i // count
                    if bias > 0:
                        x = min(a + i*span, b - (count-i)*problem.column_size)
                    elif bias < 0:
                        x = max(b - (count-i)*span, a + i*problem.column_size)
                    posts.add(at(wall, x))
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


def outside_door(source, sides, obstacles, columns, redline, occupied):
    for wall, sign in sides:
        k, c, _, _ = wall
        if (source[1 - k] - c) * sign <= 0:
            continue
        # Segment contact is closed in replay. Leave the adjoining jamb strictly
        # outside a partition even if the end of that partition has no column.
        blocked = [(axis,line,a-1,b+1) for axis,line,a,b in occupied if axis==k and line==c]
        limits = (k, c, wall[2]+1, wall[3]-1)
        for slot in slots(limits, blocked, columns, DOOR_WIDTH, source):
            middle = at(slot, (slot[2] + slot[3]) // 2)
            if any(intersects(source, middle, other) for other in obstacles(wall, middle)):
                continue
            if any(intersects(source, middle, post) for post in columns):
                continue
            if contains_line(redline, source, middle):
                yield slot


def build(problem, boxes, *, failed_entries=None):
    """Used at branch time and at replay. A new T-junction can invalidate an earlier door."""
    if len(boxes) == len(problem.rooms) and has_void(boxes.values()):
        return None, "unassigned_void"
    def interfaces(a, b):
        if wall := common(boxes[a], boxes[b]):
            yield wall

    def exterior(rid):
        box = boxes[rid]
        sides = ((w, -1 if box[1-w[0]] == w[1] else 1) for w in walls(box))
        return sides, lambda wall, middle: (v for key, v in boxes.items() if key != rid)

    result, issue = fittings(problem, boxes, supports(problem, boxes), interfaces, exterior,
                             failed_entries=failed_entries)
    if issue:
        return None, issue
    rooms = [dict(id=rid, bounds=metres(boxes[rid])) for rid in sorted(boxes)]
    return dict(units="m", rooms=rooms, **result), None


def region_obstacles(rooms, rid, wall, middle):
    # A returning wing of the entrance room can itself obstruct the approach.
    k, c = wall[:2]
    for key, room in rooms.items():
        for part in room.pieces:
            if (key == rid and c in (part[1-k], part[3-k])
                    and part[k] <= middle[k] <= part[k+2]):
                continue
            yield part


def fit_regions(problem, rooms, *, charge=None, wall_span=None, frame=None):
    """Place supports on real corners, never on seams in the area decomposition."""
    if not rooms:
        return {}, None
    def exterior(rid):
        return rooms[rid].sides, lambda w, m: region_obstacles(rooms, rid, w, m)

    if frame is not None:
        from .frame import frame_posts
        if wall_span is not None:
            return None, "frame.wall_span"
        posts, issue = frame_posts(problem, rooms, frame)
        if issue:
            return None, issue
        result, issue = fittings(problem, rooms, posts, lambda a,b: rooms[a].interfaces(rooms[b]), exterior)
        if result:
            result["column_grid"].update(x=frame["x"], y=frame["y"])
        return result, issue
    if problem.max_span:
        for room in rooms.values():
            xs, ys = zip(*room.polygon)
            if min(max(xs)-min(xs), max(ys)-min(ys)) > problem.max_span:
                return None, "interior_support_unverified"
    corners_seen = {p for room in rooms.values() for p in room.polygon}
    segments = sorted({w for room in rooms.values() for w, _ in room.sides})

    # Try both directions of the available span slack when equal bays obstruct a door.
    limit = problem.max_span or wall_span
    if wall_span is not None:
        limit = min(limit,wall_span)
    subdivided = limit and any(b-a > limit for _, _, a, b in segments)
    for bias in ((0, 1, -1) if subdivided else (0,)):
        if charge and bias:
            charge(len(rooms)**2)
        posts = wall_supports(problem, corners_seen.copy(), segments, bias=bias, wall_span=wall_span)
        result, issue = fittings(problem, rooms, posts, lambda a, b: rooms[a].interfaces(rooms[b]), exterior)
        if not issue or issue == "interfaces":
            break
    return result, issue


def fittings(problem, rooms, posts, interfaces, exterior, *, failed_entries=None):
    if not posts:
        return None, "column_grid"
    columns = [footprint(p, problem.column_size) for p in posts]
    openings = []
    occupied = []
    for link in problem.links:
        a, b, kind = link["a"], link["b"], link["kind"]
        if kind == "indirect" or a not in rooms or b not in rooms:
            continue
        faces = list(interfaces(a, b))
        if not faces:
            return None, "interfaces"
        if kind == "wall":
            continue
        width = DOOR_WIDTH if kind in DOORS else WINDOW_WIDTH
        slot = next((s for wall in faces for s in slots(wall, occupied, columns, width)), None)
        if slot is None:
            return None, "openings"
        occupied.append(slot)
        openings.append(dict(a=a, b=b, kind=kind, actors=list(link["actors"]), segment=segment(slot)))

    occupied.extend(wall for a, b in combinations(rooms, 2) for wall in interfaces(a, b))
    entrances = []
    for entry in problem.entries:
        if entry["room"] not in rooms:
            continue
        sides, obstacles = exterior(entry["room"])
        slot = next(outside_door(entry["source"], sides, obstacles, columns, problem.redline, occupied), None)
        if slot is None:
            if failed_entries is not None:
                failed_entries[entry["id"], entry["room"]] += 1
            return None, "entrances"
        occupied.append(slot)
        entrances.append(dict(id=entry["id"], room=entry["room"], actors=list(entry["actors"]),
                              role=entry["role"], segment=segment(slot)))
    grid = dict(x=metres(sorted({p[0] for p in posts})), y=metres(sorted({p[1] for p in posts})),
                columns=[metres(p) for p in posts], column_size=problem.column_size / 1000)
    return dict(openings=openings, entrances=entrances, column_grid=grid), None
