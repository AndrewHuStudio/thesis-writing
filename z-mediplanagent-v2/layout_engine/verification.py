"""Replay the recorded geometry without access to the search or its state."""
from itertools import combinations, pairwise

from .circulation import routes
from .fabric import build, footprint
from .geometry import common, contains, contains_line, corners, intersects, overlap, walls
from .inputs import digest, keyed, mm, point, require


def measure_spans(boxes, posts):
    largest = 0
    for box in boxes.values():
        for k, c, start, end in walls(box):
            ticks = sorted(p[k] for p in posts if p[1 - k] == c and start <= p[k] <= end)
            require(ticks and ticks[0] == start and ticks[-1] == end, "column_grid")
            largest = max(largest, max(b - a for a, b in pairwise(ticks)))
    return largest


def in_wall(a, b, wall):
    if not wall:
        return False
    k, c, start, end = wall
    return a[1 - k] == b[1 - k] == c and start <= a[k] < b[k] <= end


def clear(segment, columns):
    return not any(intersects(*segment, post) for post in columns)


def accessible(entry, source, problem, boxes, columns):
    a, b = map(point, entry["segment"])
    room = entry["room"]
    if not any(in_wall(a, b, wall) for wall in walls(boxes[room])):
        return False
    middle = tuple((x + y) // 2 for x, y in zip(a, b))
    others = [box for rid, box in boxes.items() if rid != room]
    return (source != middle and clear((a, b), columns) and clear((a, b), others)
            and contains_line(problem.redline, source, middle)
            and clear((source, middle), columns) and clear((source, middle), others))


def inspect(problem, geometry):
    checks = {}

    def check(name, condition):
        require(condition, name)
        checks[name] = bool(condition)

    require(isinstance(geometry, dict) and geometry.get("units") == "m", "geometry")
    rooms = keyed(geometry, "rooms")
    check("room_set", rooms.keys() == problem.rooms.keys())
    boxes, areas = {}, {}
    for rid, record in rooms.items():
        values = record.get("bounds")
        require(isinstance(values, list) and len(values) == 4, "bounds")
        x, y, r, t = boxes[rid] = tuple(map(mm, values))
        require(x < r and y < t, "bounds")
        areas[rid] = (r - x) * (t - y)
    check("area_bounds", all(room.minimum <= areas[rid] <= room.maximum
                             for rid, room in problem.rooms.items()))
    check("site_boundary", all(contains(problem.buildable, corners(box)) for box in boxes.values()))
    check("no_overlap", not any(overlap(a, b) for a, b in combinations(boxes.values(), 2)))

    shared = []
    required = [link for link in problem.links if link["kind"] != "indirect"]
    for link in required:
        a, b = link["a"], link["b"]
        if wall := common(boxes[a], boxes[b]):
            shared.append(dict(a=a, b=b, kind=link["kind"], length=(wall[3] - wall[2]) / 1000))
    check("interfaces", len(required) == len(shared))

    # Check canonical representation first, then independently measure the
    # recorded intersections, pier intervals and exterior approaches.
    rebuilt, issue = build(problem, boxes)
    require(not issue, issue)
    for key in ("openings", "entrances", "column_grid"):
        require(digest(geometry.get(key)) == digest(rebuilt[key]), key)
    geometry_digest = digest(geometry)
    require(geometry_digest == digest(rebuilt), "geometry")
    posts = list(map(point, geometry["column_grid"]["columns"]))
    columns = [footprint(p, problem.column_size) for p in posts]
    max_span = measure_spans(boxes, posts)
    check("column_grid", (problem.max_span is None or max_span <= problem.max_span)
          and all(contains(problem.buildable, corners(post)) for post in columns))
    for item in geometry["openings"]:
        a, b = map(point, item["segment"])
        wall = common(boxes[item["a"]], boxes[item["b"]])
        require(in_wall(a, b, wall) and clear((a, b), columns), "openings")
    check("openings", len(geometry["openings"]) == sum(row["kind"] != "wall" for row in required))
    sources = {item["id"]: item["source"] for item in problem.entries}
    check("entrances", len(geometry["entrances"]) == len(sources) and all(
        accessible(entry, sources[entry["id"]], problem, boxes, columns)
        for entry in geometry["entrances"]))
    paths, conflict = routes(problem, geometry["openings"], geometry["entrances"])
    check("journeys", not conflict)

    pending = ["structure_and_spans", "opening_dimensions_and_clearances",
               "turning_and_equipment_access", "professional_code_review"]
    if not paths:
        pending.append("journey_sequences")
    cid = digest([problem.revision, geometry_digest])
    receipt = dict(candidate_id=cid, input_digest=problem.revision, geometry_digest=geometry_digest,
                   checks=checks, pending=pending)
    return receipt, dict(room_areas={rid: value / 1_000_000 for rid, value in areas.items()},
                         floor_area=sum(areas.values()) / 1_000_000, journey_paths=paths,
                         shared_walls=shared, max_wall_span=max_span / 1000)
