"""Reconstruct ordered paths through portals and the actual walkable polygons."""

from collections import defaultdict, deque
from functools import lru_cache
from heapq import heappop, heappush
from itertools import combinations, pairwise
from math import cos, dist, pi

from shapely import LineString, Point, union_all
from shapely.geometry import mapping

from .shapes import LENGTH_EPS_M, finding


def point_tuple(point):
    return tuple(point.coords[0])


def path_length(points):
    return sum(dist(a, b) for a, b in pairwise(points))


def covered(shape, start, end):
    return shape.covers(Point(start) if start == end else LineString([start, end]))


def polygons(shape):
    if shape.geom_type == "Polygon" and not shape.is_empty:
        yield shape
    for part in getattr(shape, "geoms", ()):
        yield from polygons(part)


def visible_path(surface, start, end):
    # Shapely 2 geometries are immutable and compare exact coordinates, including holes.
    # The surface already represents obstacles and any width-specific erosion.
    route = _visible_path(surface, tuple(start), tuple(end))
    return list(route) if route is not None else None


@lru_cache(maxsize=2048)
def _visible_path(surface, start, end):
    """Find a point path within one component, with no gap or corner joining components."""
    for shape in polygons(surface):
        if not all(shape.covers(Point(point)) for point in (start, end)):
            continue
        if covered(shape, start, end):
            return (start, end) if start != end else (start,)
        vertices = [xy for ring in [shape.exterior, *shape.interiors] for xy in list(ring.coords)[:-1]]
        nodes = list(dict.fromkeys([start, end, *vertices]))
        lengths, parents, queue = {0: 0.0}, {}, [(0.0, 0)]
        while queue:
            length, index = heappop(queue)
            if length != lengths[index]:
                continue
            if index == 1:
                path = [end]
                while index:
                    index = parents[index]
                    path.append(nodes[index])
                return tuple(reversed(path))
            for other, point in enumerate(nodes):
                step = length + dist(nodes[index], point)
                if step < lengths.get(other, float("inf")) and covered(shape, nodes[index], point):
                    lengths[other], parents[other] = step, index
                    heappush(queue, (step, other))
    return None


def inner_portal(shape, segment, radius):
    a, b = segment
    width = dist(a, b)
    x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = (b[1] - a[1]) * radius / width, (a[0] - b[0]) * radius / width
    for sign in (1, -1):
        point = (x + sign * dx, y + sign * dy)
        if covered(shape, (x, y), point) and shape.boundary.distance(Point(point)) + LENGTH_EPS_M >= radius:
            return point
    return None


def clear_path(shape, first, last, width):
    """Verify a disk-centre path between square-on offsets from the opening midpoints."""
    radius = width / 2
    start = inner_portal(shape, first, radius)
    end = inner_portal(shape, last, radius)
    if start is None or end is None:
        return None
    if covered(shape, start, end):
        direct = Point(start) if start == end else LineString([start, end])
        if shape.boundary.distance(direct) + LENGTH_EPS_M >= radius:
            return [start] if start == end else [start, end]

    # Leave room for the straight chords used to approximate round concave corners.
    samples = 16
    search_radius = radius / cos(pi / (4 * samples)) + LENGTH_EPS_M
    eroded = shape.buffer(-search_radius, quad_segs=samples)
    inset_start = inner_portal(shape, first, search_radius + LENGTH_EPS_M)
    inset_end = inner_portal(shape, last, search_radius + LENGTH_EPS_M)
    if inset_start is None or inset_end is None:
        return None
    points = visible_path(eroded, inset_start, inset_end)
    if points:
        points = [start, *points, end]
        line = LineString(points)
        if shape.covers(line) and shape.boundary.distance(line) + LENGTH_EPS_M >= radius:
            return points
    return None


class RouteTracer:
    def __init__(self, spaces, openings):
        self.spaces = spaces
        self.doors = defaultdict(list)
        self.parts = {}
        for door in openings.values():
            if door["status"] == "valid" and door["to_id"] is not None:
                self.doors[frozenset((door["from_id"], door["to_id"]))].append(door)

    def part(self, space, first, last, minimum_width):
        first_id = first["id"] if first else None
        last_id = last["id"] if last else None
        key = space, first_id, last_id, minimum_width
        if key not in self.parts:
            shape = self.spaces[space]
            if minimum_width:
                points = clear_path(shape, first["segment_m"], last["segment_m"], minimum_width)
            else:
                reference = point_tuple(shape.representative_point())
                start = tuple(first["midpoint_m"]) if first else reference
                end = tuple(last["midpoint_m"]) if last else reference
                points = visible_path(shape, start, end)
            result = None
            if points:
                line = Point(points[0]) if len(points) == 1 else LineString(points)
                result = {"space_id": space, "from_opening_id": first_id, "to_opening_id": last_id,
                          "points_m": [list(point) for point in points], "length_m": path_length(points)}
                if minimum_width:
                    result["disk_clearance_m"] = 2 * shape.boundary.distance(line)
            self.parts[key] = result
        return self.parts[key]

    def trace(self, route, *, minimum_width=None):
        if missing := [space for space in route if space not in self.spaces]:
            return {"status": "not_evaluated", "invalid_space_ids": missing}
        positions = {None: (0.0, [], [], None)}
        for index, space in enumerate(route):
            doors = self.doors[frozenset(route[index:index + 2])] if index + 1 < len(route) else [None]
            if minimum_width:
                doors = [door for door in doors if door is None or
                         door["width_m"] + LENGTH_EPS_M >= minimum_width]
            if not doors:
                return {"status": "unrealized", "blocked_pair": route[index:index + 2]}
            next_positions = {}
            for door in doors:
                options = []
                for length, parts, used, previous in positions.values():
                    if minimum_width and (previous is None or door is None):
                        options.append((length, parts, used))
                    elif part := self.part(space, previous, door, minimum_width):
                        options.append((length + part["length_m"], [*parts, part], used))
                if options:
                    length, parts, used = min(options, key=lambda option: (option[0], option[2]))
                    identifier = door["id"] if door else None
                    next_positions[identifier] = (length, parts, [*used, identifier] if door else used, door)
            if not next_positions:
                return {"status": "unrealized", "blocked_space_id": space,
                        "entry_opening_ids": sorted(key for key in positions if key)}
            positions = next_positions
        length, parts, used, _ = positions[None]
        return {"status": "realized", "opening_ids": used, "parts": parts, "length_m": length}


def reachable(neighbours, starts, transit=None):
    reached, queue = set(starts), deque(sorted(starts))
    while queue:
        for neighbour in sorted(neighbours.get(queue.popleft(), ())):
            if neighbour not in reached:
                reached.add(neighbour)
                if transit is None or neighbour in transit:
                    queue.append(neighbour)
    return reached


def entrance_checks(topology, tracer, origins, issues):
    neighbours, instances = defaultdict(set), defaultdict(set)
    for start, end in tracer.doors:
        neighbours[start].add(end)
        neighbours[end].add(start)
    for row in topology["instances"]:
        instances[row["node_id"]].add(row["id"])
    all_ids = {row["id"] for row in topology["instances"]}
    global_reached = reachable(neighbours, origins)
    missing = sorted(all_ids - global_reached)
    if missing:
        issues.append(finding("unreachable_from_any_entrance", missing,
                              "All instances are reachable from a verified exterior opening",
                              values={"reachable_count": len(global_reached), "instance_count": len(all_ids)}))
    assignments = []
    for row in topology["entrance_assignments"]:
        starts = set().union(*(instances[key] for key in row["entrance_node_ids"]))
        targets = set().union(*(instances[key] for key in row["target_node_ids"]))
        transit = set().union(*(instances[key] for key in row["transit_node_ids"]))
        observed = reachable(neighbours, starts & origins, transit)
        assignments.append({"id": row["id"], "entrance_ids": sorted(starts & origins),
                            "transit_ids": sorted(transit), "reached_ids": sorted(targets & observed),
                            "missing_ids": sorted(targets - observed), "basis_ids": row["basis_ids"]})
        if targets - observed:
            issues.append(finding("designated_entrance_unreachable", [row["id"], *sorted(targets - observed)],
                                  "Each target is reachable from a designated entrance via permitted instances",
                                  values=assignments[-1], source={"topology_entrance_assignment_id": row["id"]}))
    return {"valid_exterior_entrance_ids": sorted(origins), "reached_ids": sorted(global_reached),
            "missing_ids": missing, "assignments": assignments}


def declared_paths(topology, tracer, origins, issues):
    plan = topology["instance_plan"]
    flows = {flow["id"]: flow for flow in topology["circulation"]}
    relations = {row["id"]: row for row in topology["relations"]}
    entrance_ids = {row["id"] for row in topology["instances"] if row["semantics"]["type"] == "entrance"}
    report = {"circulation": [], "via": []}
    for category, field, definitions in (("circulation", "flow_id", flows), ("via", "relation_id", relations)):
        for row in plan[category]:
            identifier, route = row[field], row["route"]
            definition = definitions[identifier]
            result = tracer.trace(route)
            if category == "circulation":
                exterior = {route[0], route[-1]} & entrance_ids
                result["verified_exterior_endpoint_ids"] = sorted(exterior & origins)
                if exterior - origins:
                    result.update(status="unrealized", missing_exterior_endpoint_ids=sorted(exterior - origins))
            report[category].append(row | {"kind": definition["kind"], "basis_ids": definition["basis_ids"]} | result)
            if result["status"] != "realized":
                issues.append(finding(f"{category}_unrealized", [identifier, *route],
                                      "The specified sequence has a path through verified openings",
                                      values=result, source={field: identifier}))
    return report


def flow_interactions(circulation):
    """Measure contact between the reported witness paths for different flow kinds."""
    lines, source_ids = defaultdict(list), defaultdict(set)
    for row in circulation:
        if row["status"] != "realized":
            continue
        for part in row["parts"]:
            if part["length_m"] > LENGTH_EPS_M:
                lines[row["kind"]].append(LineString(part["points_m"]))
                source_ids[row["kind"]].add(row["flow_id"])
    routes = {kind: union_all(parts) for kind, parts in lines.items()}
    results = []
    for a, b in combinations(sorted(routes), 2):
        intersection = routes[a].intersection(routes[b])
        results.append({"kinds": [a, b], "flow_ids": [sorted(source_ids[a]), sorted(source_ids[b])],
                        "shared_path_m": intersection.length, "has_contact": not intersection.is_empty,
                        "geometry": mapping(intersection) if not intersection.is_empty else None})
    return results
