"""Noded shared faces. Conceptual adjacency and service interface witnesses are never doors."""

from itertools import pairwise
from math import dist
from shapely import Point, LineString, Polygon, box, get_parts, line_merge
from shapely.geometry import mapping
from shapely.affinity import scale
from tools.layout_use import clinical
from .navigation import approach


def node(cells):
    # A projected sloping edge may have an extra vertex at a T-junction after grid rounding.
    # Insert that vertex on the opposite face. Recheck the drift instead of buffering rooms.
    points = {p for g in cells.values() for ring in [g.exterior, *g.interiors] for p in ring.coords}

    def split(ring):
        out = []
        for a, b in pairwise(ring.coords):
            out.append(a)
            if a[0] == b[0] or a[1] == b[1]:
                continue
            edge = LineString([a, b])
            x, y, u, v = edge.bounds
            hits = [p for p in points if x < p[0] < u and y < p[1] < v and edge.distance(Point(p)) < 0.00002]
            out.extend(sorted(hits, key=lambda p: dist(a, p)))
        return out

    result = {k: Polygon(split(g.exterior), [split(h) for h in g.interiors]) for k, g in cells.items()}
    if not all(g.is_valid and g.hausdorff_distance(cells[k]) < 0.000021 for k, g in result.items()):
        raise ValueError("Noding changed a face outside rounding tolerance")
    return result


def straight(geometry):
    """Maximal straight portions, separating genuine changes in direction."""
    lines = []
    for g in get_parts(line_merge(geometry)):
        if g.geom_type != "LineString" or g.is_empty:
            continue
        pts = list(g.coords)
        a = pts[0]
        for b, c in pairwise(pts[1:]):
            if LineString([a, c]).distance(Point(b)) > 1e-7:
                lines.append(LineString([a, b]))
                a = b
        lines.append(LineString([a, pts[-1]]))
    return sorted(lines, key=lambda g: -g.length)


def segment(edge, where, width):
    return [list(edge.interpolate(where + i * width / 2).coords[0]) for i in (-1, 1)]


def metres(poly, factor):
    return scale(poly, factor, factor, origin=(0, 0))


def preferred(p, k, g, wall, identifier):
    if p.spaces[k]["type"] != "consultation" or len(p.graph[k]) != 1 or not g.equals(g.envelope):
        return None
    # 02F defines furniture on a millimetre grid. Project the desired centre back to the true face.
    rect = box(*(round(u, 3) for u in g.bounds))
    seg = [[round(v, 3) for v in pt] for pt in [wall.coords[0], wall.coords[-1]]]
    trial = clinical(rect, [dict(id=identifier, segment=seg)], "consultation", True)
    if trial:
        centre = LineString(trial["openings"][identifier]).centroid
        at = wall.project(centre)
        if 0.6 <= at <= wall.length - 0.6:
            return segment(wall, at, 1.2)
    return None


def materialize(p, raw, categories, opening_kinds):
    px = node(raw)
    unit = p.mm / 1000
    rooms = {k: metres(v, unit) for k, v in px.items()}
    walls = metres(p.shell, unit)
    doors, edges, failures = [], [], []
    counter = {(e["source"], e["target"]) for e in p.edges if e["type"] == "service"}
    for r in sorted(p.edges, key=lambda t: t["type"] == "service"):
        a, b = r["source"], r["target"]
        external = r["type"] == "entrance"
        record = dict(relation=r["id"], source=a, target=b, kind=r["type"], witnesses=[])
        edges.append(record)
        if b not in rooms or (not external and a not in rooms):
            failures.append([r["id"], "missing endpoint"])
            continue
        contact = rooms[b].boundary & (walls.boundary if external else rooms[a].boundary)
        lines = straight(contact)
        record["shared_m"] = contact.length
        points = r.get("evidence", [])
        if external:
            points = [r["id"]]
        purpose = (
            "exterior"
            if external
            else (
                "door"
                if points
                else (
                    ("continuous" if categories.get(r["id"]) == "open continuity" else "contact")
                    if r["type"] == "access"
                    else r["type"]
                )
            )
        )
        # Interior portal locations are generated. Only multiplicity and identifiers came from the scan.
        busy = (a, b) in counter and r["type"] == "access"
        for i, identifier in enumerate(points or [None]):
            if purpose == "door" and opening_kinds.get(identifier) == "open_passage":
                purpose = "open_passage"
            elif points and not external:
                purpose = "door"
            width = 0.90 if purpose == "service" else 1.20
            choices = []
            for line in lines:
                if line.length < width - 1e-7:
                    continue
                aim = (i + 1) / (max(1, len(points)) + 1)
                if busy or purpose == "service":
                    aim = 0.27 if busy else 0.73
                tries = [aim, 0.5, 0.25, 0.75, 0.14, 0.86, 0.37, 0.63, 0.08, 0.92]
                if external:
                    pt = Point([j * unit for j in p.entries[r["id"]]["wall"]])
                    if line.distance(pt) > 1e-6:
                        continue
                    tries = [line.project(pt) / line.length]
                for ratio in tries:
                    x = line.length * ratio
                    if x < width / 2 - 1e-7 or x + width / 2 > line.length + 1e-7:
                        continue
                    seg = segment(line, x, width)
                    if purpose == "door":
                        for k in (a, b):
                            suggested = preferred(p, k, rooms[k], line, identifier)
                            if suggested and line.buffer(1e-6).covers(LineString(suggested)):
                                seg = suggested
                    if any(LineString(seg).distance(LineString(w["segment_m"])) < 0.05 for w in doors):
                        continue
                    if purpose in ("service", "contact", "shared_wall"):
                        choices.append((0, -line.length, abs(ratio - aim), seg))
                    else:
                        bad = sum(not approach(rooms[k], seg) for k in (a, b) if k)
                        choices.append((bad, -line.length, abs(ratio - aim), seg))
            if not choices:
                failures.append([r["id"], "no supported " + purpose])
                continue
            bad, _, _, seg = min(choices)
            rec = dict(
                id=identifier,
                relation=r["id"],
                from_id=b if external else a,
                to_id=None if external else b,
                purpose=purpose,
                segment_m=seg,
                clear=not bad if purpose not in ("service", "contact", "shared_wall") else None,
            )
            record["witnesses"].append(rec)
            if identifier:
                doors.append(rec)
            if bad:
                failures.append([r["id"], "no approach"])
    return dict(
        rooms_px={k: mapping(g) for k, g in px.items()},
        doors=doors,
        relations=edges,
        issues=failures,
        unit_mm_per_px=p.mm,
    )
