"""Replay the recorded geometry without access to the search or its state."""
from itertools import combinations, pairwise

from .circulation import routes
from .fabric import build, fit_regions, footprint, region_obstacles
from .geometry import common, contains, contains_line, corners, intersects, overlap, walls
from .inputs import digest, keyed, mm, point, read, require
from .regions import partition


def measure_spans(boundaries, posts):
    largest = 0
    for sides in boundaries.values():
        for k, c, start, end in sides:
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


def accessible(entry, source, problem, boxes, columns, regions=None):
    a, b = map(point, entry["segment"])
    room = entry["room"]
    middle = tuple((x + y) // 2 for x, y in zip(a, b))
    if regions:
        exterior = next((w for w, sign in regions[room].sides
                         if in_wall(a, b, w) and (source[1-w[0]]-w[1])*sign > 0), None)
        if exterior is None:
            return False
        others = list(region_obstacles(regions, room, exterior, middle))
        # A slice inside the same room may touch the door at an artificial seam.
        neighbors = [p for rid, area in regions.items() if rid != room for p in area.pieces]
    else:
        if not any(in_wall(a, b, wall) for wall in walls(boxes[room])):
            return False
        neighbors = others = [box for rid, box in boxes.items() if rid != room]
    return (source != middle and clear((a, b), columns) and clear((a, b), neighbors)
            and contains_line(problem.redline, source, middle)
            and clear((source, middle), columns) and clear((source, middle), others))


def rectangles(problem, geometry, check):
    require(not problem.outdoor, "outdoor_geometry")
    rooms = keyed(geometry, "rooms")
    check("room_set", rooms.keys() == problem.rooms.keys())
    boxes, areas = {}, {}
    for rid, record in rooms.items():
        values = record.get("bounds")
        require(isinstance(values, list) and len(values) == 4, "bounds")
        x, y, r, t = boxes[rid] = tuple(map(mm, values))
        require(x < r and y < t, "bounds")
        require(min(r - x, t - y) >= problem.rooms[rid].min_side, "min_side")
        areas[rid] = (r - x) * (t - y)
    check("area_bounds", all(room.minimum <= areas[rid] <= room.maximum
                             for rid, room in problem.rooms.items()))
    check("site_boundary", all(contains(problem.buildable, corners(box)) for box in boxes.values()))
    check("no_overlap", not any(overlap(a, b) for a, b in combinations(boxes.values(), 2)))
    return boxes, areas


def inspect(problem, geometry):
    checks = {}

    def check(name, condition):
        require(condition, name)
        checks[name] = bool(condition)

    require(isinstance(geometry, dict) and geometry.get("units") == "m", "geometry")
    boxes, regions, extra = {}, {}, {}
    wall_span = None
    frame = None
    if geometry.get("representation") == "orthogonal":
        regions, extra["partition"] = partition(problem, geometry)
        checks.update(room_set=True, area_bounds=True, site_boundary=True, no_overlap=True)
        areas = {rid: region.area for rid, region in regions.items()}
        boundaries = {rid: [w for w, _ in area.sides] for rid, area in regions.items()}
        if "wall_span" in geometry:
            wall_span = mm(geometry["wall_span"])
            require(wall_span > 0, "wall_span")
        if "frame" in geometry:
            frame = geometry["frame"]
            require(type(frame) is dict and wall_span is None, "frame")
        fittings, issue = fit_regions(problem, regions, wall_span=wall_span, frame=frame)
        require(not issue, issue)
        rebuilt = dict(units="m", representation="orthogonal", rooms=geometry["rooms"],
                       outdoor=geometry["outdoor"], **fittings)
        if wall_span:
            rebuilt["wall_span"] = geometry["wall_span"]
        if frame is not None:
            rebuilt["frame"] = frame
    else:
        boxes, areas = rectangles(problem, geometry, check)
        boundaries = {rid: list(walls(box)) for rid, box in boxes.items()}
        rebuilt, issue = build(problem, boxes)
        require(not issue, issue)

    def interfaces(a, b):
        if regions:
            yield from regions[a].interfaces(regions[b])
        elif wall := common(boxes[a], boxes[b]):
            yield wall

    shared = []
    required = [link for link in problem.links if link["kind"] != "indirect"]
    for link in required:
        a, b = link["a"], link["b"]
        length = sum(end-start for _, _, start, end in interfaces(a, b))
        if length:
            shared.append(dict(a=a, b=b, kind=link["kind"], length=length / 1000))
    check("interfaces", len(required) == len(shared))

    # Check canonical representation first, then independently measure the
    # recorded intersections, pier intervals and exterior approaches.
    for key in ("openings", "entrances", "column_grid"):
        require(digest(geometry.get(key)) == digest(rebuilt[key]), key)
    geometry_digest = digest(geometry)
    require(geometry_digest == digest(rebuilt), "geometry")
    posts = list(map(point, geometry["column_grid"]["columns"]))
    columns = [footprint(p, problem.column_size) for p in posts]
    if frame is not None:
        from .frame import measure_frame
        extra["structure"] = measure_frame(problem,regions,frame,posts)
        max_span = mm(extra["structure"]["max_axis_span"])
    else:
        max_span = measure_spans(boundaries, posts)
        extra["max_wall_span"] = max_span/1000
    check("column_grid", (problem.max_span is None or max_span <= problem.max_span)
          and (wall_span is None or max_span <= wall_span)
          and all(contains(problem.buildable, corners(post)) for post in columns))
    for item in geometry["openings"]:
        a, b = map(point, item["segment"])
        faces = interfaces(item["a"], item["b"])
        require(any(in_wall(a, b, w) for w in faces) and clear((a, b), columns), "openings")
    check("openings", len(geometry["openings"]) == sum(row["kind"] != "wall" for row in required))
    sources = {item["id"]: item["source"] for item in problem.entries}
    check("entrances", len(geometry["entrances"]) == len(sources) and all(
        accessible(entry, sources[entry["id"]], problem, boxes, columns, regions)
        for entry in geometry["entrances"]))
    paths, waiting, conflict = routes(problem, geometry["openings"], geometry["entrances"])
    check("journeys", not conflict)

    pending = ["structure_and_spans", "opening_dimensions_and_clearances",
               "turning_and_equipment_access", "professional_code_review"]
    if problem.gross_targets:
        pending.append("gross_area_review")
    if problem.outdoor:
        pending.append("outdoor_use_review")
    if problem.circulation_review:
        pending.append("circulation_review")
    if not paths:
        pending.append("journey_sequences")
    cid = digest([problem.revision, geometry_digest])
    receipt = dict(candidate_id=cid, input_digest=problem.revision, geometry_digest=geometry_digest,
                   checks=checks, pending=pending)
    return receipt, dict(room_areas={rid: value / 1_000_000 for rid, value in areas.items()},
                         floor_area=sum(areas.values()) / 1_000_000, journey_paths=paths,
                         shared_walls=shared,
                         waiting_paths=waiting.paths, waiting_journeys=waiting.journeys, **extra)


def replay(*, candidate: dict, site: dict, brief: dict, topology: dict):
    """Return a fresh receipt, raising ValueError for stale or modified witnesses."""
    require(isinstance(candidate, dict) and set(candidate) == {"id", "geometry", "receipt"}, "candidate")
    problem = read(site, brief, topology)
    receipt, measurements = inspect(problem, candidate["geometry"])
    require(candidate["id"] == receipt["candidate_id"], "candidate_id")
    require(digest(candidate["receipt"]) == digest(receipt), "receipt")
    return problem, receipt, measurements


def verify(*, candidate: dict, site: dict, brief: dict, topology: dict) -> dict:
    _, receipt, _ = replay(candidate=candidate, site=site, brief=brief, topology=topology)
    return receipt
