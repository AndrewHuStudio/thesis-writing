"""Structural axes are measured independently of room walls and clipped to occupied space."""

from collections import defaultdict
from itertools import pairwise, product

from .geometry import inside, on, edges
from .inputs import mm, require


def axes(problem, frame, rooms):
    require(type(frame) is dict and set(frame) == {"x", "y", "open_spaces"}, "frame")
    opened = frame["open_spaces"]
    require(
        type(opened) is list
        and all(isinstance(k, str) and k in rooms for k in opened)
        and len(set(opened)) == len(opened),
        "frame.open_spaces",
    )
    lines = []
    for i, key in enumerate(("x", "y")):
        values = frame[key]
        require(type(values) is list and 2 <= len(values) <= 256, "frame.axes")
        coordinates = list(map(mm, values))
        require(
            all(
                b - a >= problem.column_size and (problem.max_span is None or b - a <= problem.max_span)
                for a, b in pairwise(coordinates)
            ),
            "frame.span",
        )
        require(
            all(coordinates[0] <= p[i] <= coordinates[-1] for r in rooms.values() for p in r.polygon),
            "frame.coverage",
        )
        lines.append(coordinates)
    return lines


def edge_supports(rooms, xs, ys):
    """On an interrupted axis, return to the facade if the projection exceeds
    a third of the trial bay. This is a design heuristic, not a code limit.
    """
    pieces = [p for r in rooms.values() for p in r.pieces]
    supports = set()
    for k, (across, along) in enumerate(((xs, ys), (ys, xs))):
        for value in across:
            intervals = sorted((p[1 - k], p[3 - k]) for p in pieces if p[k] <= value <= p[k + 2])
            runs = []
            for a, b in intervals:
                if runs and runs[-1][1] >= a:
                    runs[-1][1] = max(runs[-1][1], b)
                else:
                    runs.append([a, b])
            for a, b in runs:
                for end in (a, b):
                    for left, right in pairwise(along):
                        if left < end < right:
                            extension = right - end if end == a else end - left
                            if 3 * extension > right - left:
                                supports.add((value, end) if k == 0 else (end, value))
                            break
    return supports


def frame_posts(problem, rooms, frame):
    """Interior posts need an explicitly nominated open space. Never omit a conflicting post."""
    from .fabric import footprint

    xs, ys = axes(problem, frame, rooms)
    posts = []
    for p in sorted(set(product(xs, ys)) | edge_supports(rooms, xs, ys)):
        containing = [
            k for k, r in rooms.items() if any(x <= p[0] <= u and y <= p[1] <= v for x, y, u, v in r.pieces)
        ]
        if not containing:
            continue
        for k in containing:
            if k not in frame["open_spaces"] and not any(on(a, b, p) for a, b in edges(rooms[k].polygon)):
                return None, "column_in_room"
        if not problem.covers_box(footprint(p, problem.column_size)):
            return None, "column_grid"
        posts.append(p)
    if not posts:
        return None, "column_grid"
    if any(
        abs(x - u) < problem.column_size and abs(y - v) < problem.column_size
        for i, (x, y) in enumerate(posts)
        for u, v in posts[i + 1 :]
    ):
        return None, "column_grid"
    return posts, None


def measure_frame(problem, rooms, frame, posts):
    """Count positive-area intersections, not bounding-box contact or touching edges."""
    xs, ys = axes(problem, frame, rooms)
    actual = set(posts)
    require(len(actual) == len(posts), "column_grid")
    required = {p for p in product(xs, ys) if any(inside(room.polygon, p) for room in rooms.values())}
    edge = edge_supports(rooms, xs, ys)
    require(required | edge == actual, "column_grid")
    bays = defaultdict(list)
    room_counts = {}
    for key, room in rooms.items():
        owned = set()
        for x, y, u, v in room.pieces:
            for i, (a, b) in enumerate(pairwise(xs)):
                if b <= x or a >= u:
                    continue
                for j, (c, d) in enumerate(pairwise(ys)):
                    if d > y and c < v:
                        owned.add((i, j))
        for idx in sorted(owned):
            bays[idx].append(key)
        room_counts[key] = len(owned)
    spans = [[(b - a) / 1000 for a, b in pairwise(axis)] for axis in (xs, ys)]
    interior = {}
    for key, room in rooms.items():
        count = sum(
            inside(room.polygon, p) and not any(on(a, b, p) for a, b in edges(room.polygon)) for p in posts
        )
        if count:
            require(key in frame["open_spaces"], "column_in_room")
            interior[key] = count
    return dict(
        max_axis_span=max(map(max, spans)),
        axis_spans_m=spans,
        active_posts=len(posts),
        edge_posts=len(edge - required),
        interior_posts=interior,
        bays_per_room=room_counts,
        max_rooms_per_bay=max(map(len, bays.values())),
        occupied_bays=[
            dict(
                x=i,
                y=j,
                rooms=ids,
                corner_posts=sum(p in actual for p in product(xs[i : i + 2], ys[j : j + 2])),
            )
            for (i, j), ids in sorted(bays.items())
        ],
    )
