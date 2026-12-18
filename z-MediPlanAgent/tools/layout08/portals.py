"""Optimize waiting interfaces before the formal opening and furniture review."""

import shapely as sh
from shapely import LineString
from tools.layout_use import waiting_test


def wall_sets(poly, reserve):
    # Use a sliding origin. Both priority orders respect corners and the existing exclusion zones.
    x, y, u, v = poly.bounds
    rows = []
    sh.prepare(reserve)
    sh.prepare(poly)
    for axis in (0, 1):
        start, stop = (x, u) if not axis else (y, v)
        for at in (y, v - 1.2) if not axis else (x, u - 1.2):
            row = []
            t = start
            while t + 0.6 < stop + 1e-7:
                seat = sh.box(t, at, t + 0.6, at + 1.2) if not axis else sh.box(at, t, at + 1.2, t + 0.6)
                if sh.covers(poly, seat) and not sh.intersects(reserve, seat):
                    row.append(seat.bounds)
                    t += 0.6
                else:
                    t += 0.1
            rows.append(row)
    for order in (rows, rows[2:] + rows[:2]):
        packed = []
        for row in order:
            for a, b, c, d in row:
                if not any(
                    min(c, u1) - max(a, x1) > 1e-7 and min(d, v1) - max(b, y1) > 1e-7
                    for x1, y1, u1, v1 in packed
                ):
                    packed.append((a, b, c, d))
        yield packed


def at(line, target):
    axis = int(line.bounds[0] == line.bounds[2])
    a, b = line.bounds[axis], line.bounds[axis + 2]
    if b - a < 1.65:
        return
    center = min(max(target, a + 0.82), b - 0.82)
    pts = [list(line.coords[0]) for _ in range(2)]
    for p, d in zip(pts, (-0.6, 0.6)):
        p[axis] = round(center + d, 3)
    return pts


def seat_halls(layout, geom, types, units, estimate=False):
    moved = []
    for unit in units:
        key = unit["hall"]
        hall = geom[key]
        adjacent = {}
        for d in layout["openings"]:
            a, b = d["from_id"], d["to_id"]
            if key in (a, b):
                adjacent[a if b == key else b] = d
        entrance = next(
            k for k in adjacent if types[k] == "corridor" and not k.startswith("topology:pod")
        )
        original = {k: v["segment"] for k, v in adjacent.items()}
        best = None
        for style in range(6):
            doors = []
            for k, pts in original.items():
                wall = geom[k].boundary & hall.boundary
                if wall.geom_type == "LineString" and types[k] != "consultation":
                    axis = int(wall.bounds[0] == wall.bounds[2])
                    center = hall.centroid.coords[0][axis]
                    if style % 2 and types[k] != "corridor":
                        pts = at(wall, center) or pts
                    elif style >= 2 and k == entrance:
                        target = wall.bounds[axis + (2 if style > 3 else 0)]
                        pts = at(wall, target) or pts
                doors.append(dict(from_id=key, to_id=k, segment_m=pts))
            lines = {d["to_id"]: LineString(d["segment_m"]).centroid.coords[0] for d in doors}
            flow = [
                dict(kind="patient", parts=[dict(space_id=key, points_m=[lines[entrance], v])])
                for k, v in lines.items()
                if k != entrance
            ]
            result = waiting_test(key, hall, dict(openings=doors, circulation=flow), multiple_walls=True)
            if best is None or len(result["seats"]) > best[0]:
                best = len(result["seats"]), doors
            if best[0] >= unit["minimum_seats"]:
                break
        if estimate:
            return best[0]
        for d in best[1]:
            old = adjacent[d["to_id"]]
            if d["segment_m"] != old["segment"]:
                old["segment"] = d["segment_m"]
                moved.append(old["id"])
    return moved


def capacity(block, pod, unit):
    """Test the specific leaf with a full-width arrival edge before committing the parent cut."""
    from collections import defaultdict
    from shapely.affinity import scale
    from tools.layout_generation import place_door, straight_segments
    from tools.layout_use import clinical

    shapes = defaultdict(list)
    for k, b in block.parts:
        shapes[k].append(sh.box(*(v / 1000 for v in b)))
    hall = pod.hall.id
    ids = {r.node: [s.id for s in pod.members if s.node == r.node] for r in pod.members}
    types = {r.id: r.kind for r in pod.members}
    if block.host == pod.hall.node:
        shapes["entry"] = [sh.box(0, -3, block.width / 1000, 0)]
    geom = {k: sh.union_all(v).simplify(0) for k, v in shapes.items()}
    links = block.links + [(block.host, "entry")]
    layout = dict(openings=[])
    for a, b in dict.fromkeys(links):
        if pod.hall.node not in (a, b):
            continue
        node = b if a == pod.hall.node else a
        for raw in ids.get(node, [node]):
            wall = geom[hall].boundary & geom[raw].boundary
            pts = place_door(straight_segments(scale(wall, xfact=1000, yfact=1000, origin=(0, 0))), 1200)
            if not pts:
                return 0
            ref = "topology:" + raw + ":1" if raw not in types else raw
            if raw != ref:
                geom[ref] = geom[raw]
                types[ref] = "corridor"
            door = dict(id=ref, from_id=hall, to_id=ref, segment=[[x / 1000, y / 1000] for x, y in pts])
            if types[ref] == "consultation":
                fit = clinical(geom[ref], [door], types[ref], True)
                if not fit:
                    return 0
                door["segment"] = fit["openings"][ref]
            layout["openings"].append(door)
    return seat_halls(layout, geom, types, [unit], estimate=True)
