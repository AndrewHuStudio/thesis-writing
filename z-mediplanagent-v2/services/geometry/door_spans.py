"""Compare door centres along verified rectangular layouts. No clearance or turning claim."""
from collections import defaultdict
from itertools import pairwise
from math import dist, floor, fsum

from .fabric import footprint
from .geometry import intersects
from .inputs import DOORS, mm, point, require


def _centre(opening):
    a, b = map(point, opening["segment"])
    return tuple((x + y) // 2 for x, y in zip(a, b))


def _blocked(a, b, box, columns):
    # A segment between two points on a rectangle's boundary lies in its
    # interior except when the endpoints share a wall.
    if any(a[k] == b[k] and a[k] in (box[k], box[k + 2]) for k in (0, 1)):
        return True
    return any(intersects(a, b, column) for column in columns)


def measure(problem, geometry, paths):
    """Return one observation per brief journey, in its original order."""
    entries = {e["id"]: e for e in geometry["entrances"]}
    bounds = {r["id"]: tuple(map(mm, r["bounds"])) for r in geometry["rooms"]}
    columns = [footprint(point(p), problem.column_size) for p in geometry["column_grid"]["columns"]]
    doors = defaultdict(list)
    for opening in geometry["openings"]:
        if opening["kind"] in DOORS:
            rooms = frozenset((opening["a"], opening["b"]))
            for actor in opening["actors"]:
                doors[rooms, actor].append(_centre(opening))
    result = []
    for jid, trip in problem.journeys.items():
        path = paths.get(jid)
        require(path and len(path) > 1, "journey_path")
        actor = trip["actor"]
        legs = [doors[frozenset((a, b)), actor] for a, b in pairwise(path)]
        require(all(legs), "journey_door")
        entrance = problem.journey_routes.get(jid, {}).get("entrance")
        if not entrance:
            result.append(dict(doors=len(legs), status="unassigned_entrance"))
            continue
        entry = entries.get(entrance)
        require(entry and entry["room"] == path[0] and actor in entry["actors"]
                and entry["role"] != "exit", "journey_entrance")
        if any(len(leg) > 1 for leg in legs):
            result.append(dict(doors=len(legs), status="ambiguous_door"))
            continue
        points = [_centre(entry), *(leg[0] for leg in legs)]
        if any(a == b for a, b in pairwise(points)):
            result.append(dict(doors=len(legs), status="retrace"))
        elif any(_blocked(a, b, bounds[room], columns) for room, (a, b) in zip(path, pairwise(points))):
            result.append(dict(doors=len(legs), status="obstructed"))
        else:
            total = fsum(dist(a, b) for a, b in pairwise(points))
            result.append(dict(doors=len(legs), status="measured", span_mm=floor(total + 0.5)))
    return result
