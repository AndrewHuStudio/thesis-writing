"""Audit issued metric geometry independently of generator scores or proposed edges."""

from collections import Counter, defaultdict
from itertools import pairwise
from math import dist, isfinite

import shapely as sh
from shapely.geometry import shape

from tools.layout09.integrity import envelope, slots
from tools.layout_design import polygon
from tools.layout_geometry.routes import visible_path
from tools.layout_geometry.shapes import AREA_EPS_M2, LENGTH_EPS_M, compare_spaces

from .routes import ACCESS, ENTRY, TRANSIT, midpoint, paths_by_role, statistics


def placed_seats(rooms, furniture, issues):
    counts = Counter()
    seats = []
    labels = []
    for item in furniture:
        if item["kind"] != "seat":
            continue
        key = item["room_id"]
        rect = sh.box(*item["box"])
        if (
            key not in rooms
            or rooms[key]["kind"] != "hall"
            or not rect.area
            or not sh.box(*rooms[key]["clear"]).buffer(LENGTH_EPS_M).covers(rect)
        ):
            issues.append("seat_outside:" + key)
            continue
        seats.append(rect)
        labels.append(key)
    if seats:
        rejected = set()
        pairs = sh.STRtree(seats).query(seats, predicate="intersects")
        for i, j in zip(*pairs):
            if i < j and (seats[i] & seats[j]).area > AREA_EPS_M2:
                issues.append("seat_overlap:" + labels[i])
                rejected.add(j)
        counts.update(key for i, key in enumerate(labels) if i not in rejected)
    return counts


def room_audit(rooms, inset, furniture, units, issues):
    errors, coverage, seats = [], {}, 0
    placed = placed_seats(rooms, furniture, issues) if furniture is not None else None
    seats_required = {u["hall"]: u.get("minimum_seats", 0) for u in units}
    for key, row in rooms.items():
        bounds = row["box"]
        a, b, c, d = bounds
        u, v, x, y = row["clear"]
        if not all(map(isfinite, (*bounds, u, v, x, y))) or not a <= u < x <= c or not b <= v < y <= d:
            issues.append("invalid_bounds:" + key)
            continue
        coverage[key] = sh.box(*[round(n, 7) for n in bounds])
        net = (x - u) * (y - v)
        if row["kind"] == "corridor":
            continue
        if max(abs(m - inset) for m in (u - a, v - b, c - x, d - y)) > LENGTH_EPS_M:
            issues.append("incorrect_inset:" + key)
        if not isfinite(row["net"]) or abs(row["net"] - net) > 0.001:
            issues.append("reported_area:" + key)
        target = row.get("target")
        if not target or not isfinite(target) or target <= 0:
            issues.append("missing_target:" + key)
        else:
            errors.append(abs(net - target))
            if errors[-1] > 0.01 + AREA_EPS_M2:
                issues.append("net_area:" + key)
        if row["kind"] == "hall":
            capacity = row.get("seats", 0)
            if placed is not None and placed[key] != capacity:
                issues.append("seat_count:" + key)
                capacity = placed[key]
            minimum = max(1, row.get("minimum_seats", 0), seats_required.get(key, 0))
            if type(capacity) is not int or capacity < minimum:
                issues.append("waiting_capacity:" + key)
            if type(capacity) is int and capacity > 0:
                seats += capacity
    return coverage, {"seats": seats, "area_error": round(max(errors, default=0), 6)}


def site_audit(project, mass, outset, issues):
    site = project["layout_site"]
    if site.get("units") != "m":
        issues.append("non_metric_site")
    parcel = polygon(site["boundary"])
    envelope_area = sh.union_all([polygon(a) for a in site["buildable_areas"]])
    fixed = sh.union_all([polygon(k) for k in project.get("fixed_objects", [])])
    skin = mass.buffer(outset, join_style="mitre")
    outside = (skin - (parcel & envelope_area)).area
    occupied = (skin & fixed).area
    if outside > AREA_EPS_M2:
        issues.append("outside_buildable")
    if occupied > AREA_EPS_M2:
        issues.append("fixed_overlap")
    values = {
        "footprint_m2": round(skin.area, 6),
        "outside_m2": round(outside, 6),
        "fixed_overlap_m2": round(occupied, 6),
    }
    if mass.geom_type != "Polygon":
        issues.append("disconnected_footprint")
    else:
        shape = envelope(mass)
        gaps = sum(g.area for g in slots(mass, float("inf")))
        unfixed = ((sh.Polygon(mass.exterior) - mass) - fixed).area
        values.update({k: shape[k] for k in ("open", "slit8", "inside", "hull_fill", "compact", "steps")})
        values.update(
            all_gaps=round(gaps, 6),
            wide_only=round(gaps - shape["slit8"], 6),
            unassigned=round(unfixed, 6),
        )
    return values, parcel - (skin | fixed)


def contact_audit(rooms, shapes, required, issues):
    conflicts = []
    links, _ = compare_spaces(shapes, conflicts)
    for row in conflicts:
        issues.append("space_overlap:" + ",".join(sorted(row["object_ids"])))
    lengths = defaultdict(float)
    seams = 0.0
    for keys, edge in links.items():
        one, two = (rooms[k] for k in keys)
        names = frozenset([one["name"], two["name"]])
        lengths[names] = max(lengths[names], edge.length)
        if one["group"] != two["group"] and "corridor" not in (one["kind"], two["kind"]):
            seams += edge.length
    for a, b in required:
        if lengths[frozenset([a, b])] < 1.2 - LENGTH_EPS_M:
            issues.append("required_wall:" + a + "/" + b)
    return links, round(seams, 4)


def approach(entry, room, segment, outside, outset):
    center = midpoint(*segment)
    offset = list(center)
    axis = 0 if segment[0][0] == segment[1][0] else 1
    offset[axis] += (-1 if abs(center[axis] - room["box"][axis]) <= LENGTH_EPS_M else 1) * outset
    line = visible_path(outside, tuple(entry), tuple(offset))
    if line:
        return round(sum(dist(p, q) for p, q in pairwise(line)) + outset, 6)
    return None


def valid_doors(project, plan, rooms, mass, contacts, outside, outset, issues):
    anchors = {row["id"]: row["point"] for row in project["layout_site"]["entrance_anchors"]}
    walls = {w["id"]: w for w in plan.get("walls", [])}
    solid = shape(plan["solid"]) if "solid" in plan else None
    if solid is not None:
        if not solid.is_valid or solid.area <= 0:
            issues.append("invalid_solid")
            return [], 0
        sh.prepare(solid)
    arrivals, valid, ids = {}, [], set()
    runs = defaultdict(list)
    outside = outside.simplify(1e-7).buffer(1e-7, join_style="mitre")
    for door in plan.get("doors", []):
        key = door["id"]
        if key in ids:
            issues.append("duplicate_door:" + key)
            continue
        ids.add(key)
        if len(door["spaces"]) != 2:
            issues.append("door_endpoints:" + key)
            continue
        a, b = door["spaces"]
        p, q = door["segment"]
        width = dist(p, q)
        window = door["kind"] == "window"
        if (
            not isfinite(width)
            or width <= LENGTH_EPS_M
            or not 0 < door["width"] <= width + LENGTH_EPS_M
            or abs(door["width"] - width) > LENGTH_EPS_M
            or not window
            and not 0 < door["clear_width"] <= width + LENGTH_EPS_M
        ):
            issues.append("opening_width:" + key)
            continue
        exterior = b in anchors
        if walls:
            wall = walls.get(door.get("wall_id"))
            if (
                not wall
                or set(wall["spaces"]) != ({a} if exterior else {a, b})
                or not sh.LineString(wall["axis"]).buffer(LENGTH_EPS_M).covers(sh.LineString([p, q]))
            ):
                issues.append("host_mismatch:" + key)
                continue
        reference = contacts.get(frozenset([a, b]))
        if exterior and a in rooms:
            reference = mass.boundary & sh.box(*rooms[a]["box"]).boundary
        if (
            reference is None
            or reference.is_empty
            or not reference.buffer(LENGTH_EPS_M).covers(sh.LineString([p, q]))
        ):
            issues.append("off_wall:" + key)
            continue
        if solid is not None:
            trace = sh.LineString([p, q])
            if solid.intersects(trace) and (solid & trace).length > LENGTH_EPS_M:
                issues.append("solid_blockage:" + key)
                continue
        if door["role"] not in {*ACCESS, "all"}:
            issues.append("unknown_role:" + key)
            continue
        if exterior:
            if (
                b not in ENTRY
                or door["role"] not in {ENTRY[b], "all"}
                or window
                or rooms[a]["kind"] not in TRANSIT
            ):
                issues.append("wrong_entrance:" + key)
                continue
            length = approach(anchors[b], rooms[a], [p, q], outside, outset)
            if length is None:
                issues.append("approach_blocked:" + key)
                continue
            arrivals[b] = length
        axis = 0 if p[0] == q[0] else 1
        runs[axis, round(p[axis], 6)].append((*sorted([p[1 - axis], q[1 - axis]]), key))
        valid.append(door)
    for line in runs.values():
        for (_, end, k), (start, _, j) in pairwise(sorted(line)):
            if end - start > LENGTH_EPS_M:
                issues.append("opening_overlap:" + k + "/" + j)
    for key in sorted(anchors.keys() - arrivals.keys()):
        issues.append("missing_entrance:" + key)
    return valid, round(sum(arrivals.values()), 4)


def audit(project, plan, required):
    issues = []
    rooms = {r["id"]: r for r in plan.get("rooms", [])}
    if not rooms or len(rooms) != len(plan["rooms"]):
        return {}, ["empty_or_duplicate_rooms"], {}
    inset, outset = plan.get("inset", 0.08), plan.get("outset", 0.16)
    if plan.get("walls"):
        exterior = next((w for w in plan["walls"] if w["kind"] == "exterior"), None)
        if exterior:
            inset = exterior["inset"]
            outset = exterior["thickness"] - inset
    shapes, values = room_audit(rooms, inset, plan.get("furniture"), project.get("waiting_units", []), issues)
    if len(shapes) != len(rooms):
        return values, issues, {}
    mass = sh.union_all(list(shapes.values()))
    site, outside = site_audit(project, mass, outset, issues)
    links, seams = contact_audit(rooms, shapes, required, issues)
    valid, distance = valid_doors(project, plan, rooms, mass, links, outside, outset, issues)
    if values["seats"] < project.get("minimum_waiting_seats", 0):
        issues.append("too_few_seats")
    windows = {frozenset(d["spaces"]) for d in valid if d["kind"] == "window"}
    for expected in project.get("layout_interfaces", ()):
        if (
            expected["kind"] == "service"
            and frozenset([expected["from_id"], expected["to_id"]]) not in windows
        ):
            issues.append("required_window:" + expected["id"])
    records, graph = paths_by_role(project, rooms, valid, issues, plan.get("furniture", []))
    traffic = sum(g.area for k, g in shapes.items() if rooms[k]["kind"] == "corridor")
    kinds = Counter(r["kind"] for r in rooms.values())
    values.update(
        site,
        traffic_share=round(traffic / mass.area, 6),
        shared_m=seams,
        clinics=kinds["consultation"],
        approach_m=distance,
    )
    values.update(graph)
    values.update(statistics(rooms, records))
    return values, issues, records


def check(project, plan, required=()):
    """Return independent measurements and blocking issues. Missing paths never score zero."""
    values, issues, _ = audit(project, plan, required)
    return values, issues


def paths(project, plan):
    """Export paths through validated openings. Call check before using them as evidence."""
    return audit(project, plan, ())[2]
