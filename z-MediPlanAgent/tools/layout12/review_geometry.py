"""Check the delivered floor, independent of any generator-supplied scores or links."""

from collections import Counter
from math import isfinite

import shapely as sh
from shapely.geometry import shape

from experiments.layout10 import audit_site as client
from experiments.layout10.clearance import clear
from tools.layout10.doors import conflicts
from tools.layout10.partition import instances
from tools.layout10.review import contact_audit, room_audit, site_audit
from tools.layout_geometry.shapes import AREA_EPS_M2, LENGTH_EPS_M

from .review_routes import ARRIVALS, CIRCULATION, STAFF, TRANSIT, entries


def inventory(case, rooms, issues):
    schedule = case.get("schedule")
    if not schedule:
        issues.append("missing_schedule")
        return
    promised = instances(schedule)
    rows = (s for s in schedule for _ in range(s["count"]))
    for expected, spec in zip(promised, rows, strict=True):
        key = expected["id"]
        if key not in rooms:
            issues.append("missing_space:" + key)
            continue
        actual = rooms[key]
        if any(actual[field] != expected[field] for field in ("kind", "group", "name", "target")):
            issues.append("schedule:" + key)
        x, y, u, v = actual["clear"]
        w, d = u - x, v - y
        if min(w, d) < spec.get("mindim", 0) - LENGTH_EPS_M:
            issues.append("short_side:" + key)
        if (
            w * d < spec.get("min_area", 0) - 0.01 - AREA_EPS_M2
            or w * d > spec.get("max_area", float("inf")) + 0.01 + AREA_EPS_M2
        ):
            issues.append("area_range:" + key)
        if actual["seats"] < expected["minimum_seats"]:
            issues.append("seats:" + key)
    for k in sorted(rooms.keys() - {r["id"] for r in promised}):
        if rooms[k]["kind"] not in CIRCULATION:
            issues.append("unrequested_space:" + k)


def check_door_links(project, rooms, doors, links, mass, solid, axes, anchors, issues):
    windows = set()
    for k, d in doors.items():
        a, b = d["spaces"]
        if a not in rooms or (b not in rooms and b not in anchors):
            issues.append("door_endpoints:" + k)
            continue
        ref = mass.boundary & axes[a].boundary if b in anchors else links.get(frozenset([a, b]))
        seg = sh.LineString(d["segment"])
        if ref is None or ref.is_empty or not ref.buffer(LENGTH_EPS_M).covers(seg):
            issues.append("off_wall:" + k)
        if d["role"] not in ARRIVALS | STAFF | {"all"}:
            issues.append("unknown_role:" + k)
        if solid.intersects(seg) and (solid & seg).length > LENGTH_EPS_M:
            issues.append("solid_blockage:" + k)
        if d["kind"] == "window":
            windows.add(frozenset([a, b]))
        elif b in anchors and d["role"] in ARRIVALS and rooms[a].get("zone") == "back":
            issues.append("patient_to_back:" + k)
    for link in project.get("layout_interfaces", []):
        if link["kind"] == "service" and frozenset((link["from_id"], link["to_id"])) not in windows:
            issues.append("required_window:" + link["id"])


def geometry(case, plan, issues):
    project = case["project"]
    ids = {}
    for key in ("rooms", "doors", "walls"):
        records = plan.get(key, ())
        ids[key] = {row["id"]: row for row in records}
        if not records or len(ids[key]) != len(records):
            issues.append("inventory:" + key)
    if "solid" not in plan or "furniture" not in plan:
        issues.append("missing_detail")
    if issues:
        return {}, {}
    rooms, walls, doors = ids["rooms"], ids["walls"], ids["doors"]
    furniture = plan["furniture"]
    solid = shape(plan["solid"])
    if not solid.is_valid or not isfinite(solid.area) or solid.area <= 0:
        issues.append("invalid_solid")
        return {}, {}
    sh.prepare(solid)

    def unique_thickness(field, selected):
        values = {w[field] for w in selected}
        if len(values) != 1 or not all(isfinite(t) for t in values):
            raise ValueError("Inconsistent " + field)
        return next(iter(values))

    inset = unique_thickness("inset", walls.values())
    outer = unique_thickness("thickness", [w for w in walls.values() if len(w["spaces"]) == 1])
    outset = outer - inset
    for k, w in walls.items():
        if len(w["spaces"]) == 2 and abs(w["thickness"] - 2 * inset) > LENGTH_EPS_M:
            issues.append("wall_thickness:" + k)
    if not 0.06 <= 2 * inset <= outer <= 0.60:
        issues.append("wall_thickness")
    for field, observed in (("inset", inset), ("outset", outset)):
        if abs(plan.get(field, observed) - observed) > LENGTH_EPS_M:
            issues.append("reported_" + field)

    inventory(case, rooms, issues)
    prohibited = [*case.get("separate", [])]
    for link in project.get("layout_interfaces", []):
        if link["kind"] in {"no_direct_access", "service"}:
            prohibited.append((link["from_id"], link["to_id"]))
    actual = {frozenset(d["spaces"]) for d in doors.values() if d["kind"] != "window"}
    for a, b in prohibited:
        if a not in rooms or b not in rooms or a == b:
            issues.append("invalid_separation:" + a + "/" + b)
        elif frozenset((a, b)) in actual:
            issues.append("forbidden_access:" + a + "/" + b)
    # Lobby seats are checked as fixtures but cannot satisfy a department waiting target.
    waiting = [f for f in furniture if f["kind"] == "seat" and rooms[f["room_id"]]["kind"] == "hall"]
    axes, metrics = room_audit(rooms, inset, waiting, project.get("waiting_units", []), issues)
    if len(axes) != len(rooms):
        return metrics, {}
    finished = {k: sh.box(*row["clear"]) for k, row in rooms.items()}
    for k, row in rooms.items():
        if not isfinite(row["net"]):
            issues.append("reported_area:" + k)
        x, y, u, v = row.get("approach", row["clear"])
        if u <= x or v <= y or not finished[k].buffer(LENGTH_EPS_M).covers(sh.box(x, y, u, v)):
            issues.append("invalid_approach:" + k)
    if metrics["seats"] < project.get("minimum_waiting_seats", 0):
        issues.append("too_few_seats")
    lobby = sum(finished[k].area for k, r in rooms.items() if r["kind"] == "lobby")
    if lobby + AREA_EPS_M2 < project.get("lobby_min", 0):
        issues.append("lobby_area")
    mass = sh.union_all(list(axes.values()))
    site, outside = site_audit(project, mass, outset, issues)
    links, seams = contact_audit(rooms, axes, case.get("required", ()), issues)
    occupied = sh.union_all([solid, mass])
    client.check_site({"project": {"fixed_objects": [], **project}}, occupied, issues)
    client.check_rooms(rooms, axes, finished, solid, issues)
    client.check_walls(walls, axes, doors, solid, issues)
    fixtures = client.check_furniture(furniture, rooms, finished, issues)
    anchors = {a["id"] for a in project["layout_site"]["entrance_anchors"]}
    graph = client.check_doors(doors, walls, axes, anchors, solid, fixtures, issues)
    traffic_view = {k: r | {"kind": "corridor"} if r["kind"] in CIRCULATION else r for k, r in rooms.items()}
    reached = client.reachability(graph, traffic_view, anchors, issues)
    check_door_links(project, rooms, doors, links, mass, solid, axes, anchors, issues)
    clashes = conflicts(plan["doors"], plan["solid"], furniture)
    issues.extend(clashes)
    issues.extend("clearance:" + "/".join(f) for f in clear(plan, 0.9))
    arrivals = entries(project, rooms, plan["doors"], outside, outset, issues) if not issues else {}

    kinds = Counter(r["kind"] for r in rooms.values())
    circulation = sum(axes[k].area for k, r in rooms.items() if r["kind"] in CIRCULATION)
    corridors = sum(axes[k].area for k, r in rooms.items() if r["kind"] == "corridor")
    net = sum(finished[k].area for k, r in rooms.items() if r["kind"] not in CIRCULATION)
    metrics.update(
        site,
        wall_m2=round(solid.area, 5),
        collisions=len(clashes),
        lobby_m2=round(lobby, 5),
        rooms=sum(n for kind, n in kinds.items() if kind not in TRANSIT),
        spaces=len(rooms),
        occupied_m2=round(occupied.area, 6),
        reachable=reached,
        clinics=kinds["consultation"],
        net_m2=round(net, 4),
        shared_m=seams,
        traffic_share=round(circulation / mass.area, 6),
        corridor_share=round(corridors / mass.area, 6),
        windows=sum(d["kind"] == "window" for d in doors.values()),
        doors=sum(d["kind"] != "window" for d in doors.values()),
        approach_m=round(sum(e["approach_m"] for e in arrivals.values()), 4) if arrivals else None,
    )
    return metrics, arrivals
