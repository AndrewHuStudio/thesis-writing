"""Independent client-side reading of exported plans. No optimizer or design metrics."""

from collections import Counter, defaultdict
from math import dist

import networkx as nx
from shapely import LineString, Point, Polygon, STRtree, box, prepare, union_all
from shapely.geometry import shape

EPS = 1e-5
TRAFFIC = {"corridor", "hall"}
LEAVES = {"open": 0, "window": 0, "sliding": 0, "automatic": 0, "single": 1, "double": 2, "unequal": 2}
LEAF_THICKNESS = 0.04  # Layout10 experimental open-leaf allowance, not a code value.


def polygon(row):
    data = row["polygon"]
    return Polygon(data["exterior"], data["holes"])


def inventory(case, rooms, axes, errors):
    def signature(r, area):
        return r["group"], r["name"], r["kind"], area

    delivered = [r for r in rooms.values() if r["kind"] != "corridor"]
    if case.get("schedule"):
        promised = Counter(signature(r, r["area"]) for r in case["schedule"] for _ in range(r["count"]))
        observed = Counter(signature(r, r["target"]) for r in delivered)
        if observed != promised:
            errors.append("schedule")
    for a, b in case.get("required", []):
        left = [axes[r["id"]].boundary for r in delivered if r["name"] == a]
        right = [axes[r["id"]].boundary for r in delivered if r["name"] == b]
        if not any((x & y).length > EPS for x in left for y in right):
            errors.append(f"shared_wall:{a}:{b}")
    return len([r for r in delivered if r["kind"] != "hall"])


def check_site(case, occupied, errors):
    p = case["project"]
    site = p["layout_site"]
    parcel = polygon(site["boundary"])
    buildable = union_all([polygon(a) for a in site["buildable_areas"]])
    if not parcel.buffer(EPS).covers(occupied):
        errors.append("red_line")
    if not buildable.buffer(EPS).covers(occupied):
        errors.append("setback")
    for obj in p["fixed_objects"]:
        if (occupied & polygon(obj)).area > EPS:
            errors.append("fixed:" + obj["id"])


def overlaps(parts, labels, errors, name):
    if not parts:
        return
    tree = STRtree(parts)
    for i, j in tree.query(parts, predicate="intersects").T:
        if i < j and (parts[i] & parts[j]).area > EPS:
            a, b = sorted([labels[i], labels[j]])
            errors.append(f"{name}:{a}:{b}")


def check_rooms(rooms, axes, clear, solid, errors):
    overlaps(list(axes.values()), list(rooms), errors, "overlap")
    for key, r in rooms.items():
        inner = clear[key]
        if not inner.area or not axes[key].buffer(EPS).covers(inner):
            errors.append("clear_dimensions:" + key)
        if abs(inner.area - r["net"]) > 0.01 + EPS:
            errors.append("net_area:" + key)
        if r["kind"] != "corridor" and (r["target"] is None or abs(inner.area - r["target"]) > 0.01 + EPS):
            errors.append("target:" + key)
        if solid.intersects(inner.buffer(-EPS)):
            errors.append("wall_intrusion:" + key)


def check_walls(walls, axes, doors, solid, errors):
    hosted = defaultdict(float)
    faces = defaultdict(list)
    for d in doors.values():
        hosted[d["wall_id"]] += LineString(d["segment"]).length
    for key, w in walls.items():
        line = LineString(w["axis"])
        if line.length <= EPS or w["thickness"] <= 0:
            errors.append("wall_size:" + key)
        if not 1 <= len(w["spaces"]) <= 2:
            errors.append("wall_spaces:" + key)
        for rid in w["spaces"]:
            if rid not in axes or not axes[rid].boundary.buffer(EPS).covers(line):
                errors.append("wall_axis:" + key)
            faces[rid].append(line)
        if abs((line - solid).length - hosted[key]) > EPS:
            errors.append("wall_gaps:" + key)
    for rid, g in axes.items():
        lines = faces[rid]
        if (
            abs(sum(v.length for v in lines) - g.length) > EPS
            or abs(union_all(lines).length - g.length) > EPS
        ):
            errors.append("wall_coverage:" + rid)


def check_furniture(items, rooms, clear, errors):
    labels, geometries = [], []
    counts = Counter(item["room_id"] for item in items if item["kind"] == "seat")
    for key, room in rooms.items():
        if counts[key] != room["seats"] or counts[key] < room.get("minimum_seats", 0):
            errors.append("seats:" + key)
    for i, item in enumerate(items):
        geom = box(*item["box"])
        key = item["room_id"]
        label = f"{key}:{item['kind']}:{i}"
        if key not in clear or not geom.area or not clear[key].buffer(EPS).covers(geom):
            errors.append("furniture:" + label)
        if key in rooms and "approach" in rooms[key] and (geom & box(*rooms[key]["approach"])).area > EPS:
            errors.append("occupied_approach:" + label)
        labels.append(label)
        geometries.append(geom)
    overlaps(geometries, labels, errors, "furniture_overlap")
    return geometries, STRtree(geometries)


def check_leaf(leaf, door_id, solid, furniture, errors):
    hinge = leaf["hinge"]
    radius = dist(hinge, leaf["tip"])
    arc = leaf["arc"]
    if (
        radius <= 0
        or len(arc) < 3
        or min(dist(leaf["tip"], q) for q in [arc[0], arc[-1]]) > 0.002
        or any(abs(dist(hinge, q) - radius) > 0.002 for q in arc)
        or abs(dist(arc[0], arc[-1]) - 2**0.5 * radius) > 0.002
    ):
        errors.append("swing_arc:" + door_id)
    sweep = Polygon(leaf["sweep"])
    if not sweep.is_valid or sweep.area < 0.7 * radius**2 or sweep.area <= 0:
        errors.append("sweep:" + door_id)
        return None
    if sweep.symmetric_difference(Polygon([hinge, *arc])).area > EPS:
        errors.append("sweep_mismatch:" + door_id)
    if solid.intersects(sweep.buffer(-EPS)):
        errors.append("swing_wall:" + door_id)
    bodies, tree = furniture
    for j in tree.query(sweep):
        if (sweep & bodies[j]).area > EPS:
            errors.append(f"swing_furniture:{door_id}:{j}")
    return sweep


def check_mechanism(d, path, solid, furniture, errors):
    key, kind = d["id"], d["kind"]
    frames = [Polygon(points) for points in d.get("frame", [])]
    sliders = d.get("sliders", [])
    leaves = d["leaves"]
    if len(leaves) != LEAVES.get(kind) or len(sliders) != {"sliding": 1, "automatic": 2}.get(kind, 0):
        errors.append("mechanism:" + key)
    if len(frames) != (0 if kind == "open" else 2):
        errors.append("frame:" + key)
    gap = (path - union_all(frames)).length
    net = 0 if kind == "window" else gap - LEAF_THICKNESS * len(leaves)
    if (
        abs(path.length - d["width"]) > EPS
        or abs(net - d["clear_width"]) > EPS
        or (kind != "window" and net <= 0)
    ):
        errors.append("door_width:" + key)
    if leaves and abs(sum(dist(leaf["hinge"], leaf["tip"]) for leaf in leaves) - gap) > EPS:
        errors.append("leaf_span:" + key)
    for leaf in leaves:
        if Point(leaf["hinge"]).distance(path) > 0.3:
            errors.append("hinge:" + key)
    for s in sliders:
        travel = LineString(s["travel"])
        if travel.length <= EPS or abs(LineString(s["panel"]).length * len(sliders) - gap) > EPS:
            errors.append("slider_panel:" + key)
        if solid.intersects(travel) or furniture[1].query(travel, predicate="intersects").size:
            errors.append("blocked_slider:" + key)


def check_doors(doors, walls, axes, anchors, solid, furniture, errors):
    sweeps, owners = [], []
    graph = nx.Graph()
    graph.add_nodes_from(axes)
    graph.add_nodes_from(anchors)
    segments = []
    for key, d in doors.items():
        path = LineString(d["segment"])
        a, b = d["spaces"]
        host = walls.get(d["wall_id"])
        if not host or not LineString(host["axis"]).buffer(EPS).covers(path):
            errors.append("host:" + key)
        elif set(host["spaces"]) != {a, b} - anchors:
            errors.append("host_rooms:" + key)
        for room_id in (a, b):
            if room_id not in anchors and (
                room_id not in axes or not axes[room_id].boundary.buffer(EPS).covers(path)
            ):
                errors.append("interface:" + key)
        segments.append(path)
        check_mechanism(d, path, solid, furniture, errors)
        if d["kind"] == "window":
            continue
        if (solid & path).length > EPS:
            errors.append("blocked:" + key)
        if a in graph and b in graph:
            graph.add_edge(a, b)
        for leaf in d["leaves"]:
            sweep = check_leaf(leaf, key, solid, furniture, errors)
            if sweep is not None:
                sweeps.append(sweep)
                owners.append(key)
    overlaps(sweeps, owners, errors, "swing_overlap")
    door_ids = list(doors)
    for i, j in STRtree(segments).query(segments).T:
        if i < j and (segments[i] & segments[j]).length > EPS:
            errors.append(f"door_overlap:{door_ids[i]}:{door_ids[j]}")
    return graph


def reachability(graph, rooms, anchors, errors):
    # No route may use an ordinary room or the exterior as a shortcut.
    for key in anchors:
        if not graph.degree(key):
            errors.append("missing_entry:" + key)
    circulation = {k for k, r in rooms.items() if r["kind"] in TRAFFIC}
    corridor_graph = graph.subgraph(circulation)
    visited = set()
    for key in anchors:
        for other in graph[key]:
            if other in circulation:
                visited.update(nx.node_connected_component(corridor_graph, other))
    reachable = visited | {k for v in visited for k in graph[v]}
    for key in rooms:
        if key not in reachable:
            errors.append("unreachable:" + key)
    return len(reachable & set(rooms))


def check(case, plan):
    """Recompute from room boundaries, solids, door geometry and client inputs only."""
    errors = []

    def unique(field):
        records = {r["id"]: r for r in plan[field]}
        if not records or len(records) < len(plan[field]):
            errors.append("inventory:" + field)
        return records

    rooms, walls, doors = (unique(key) for key in ("rooms", "walls", "doors"))
    axes = {k: box(*r["box"]) for k, r in rooms.items()}
    clear = {k: box(*r["clear"]) for k, r in rooms.items()}
    total = inventory(case, rooms, axes, errors)
    solid = shape(plan["solid"])
    if not solid.is_valid or solid.area <= 0:
        return {"ok": False, "issues": errors + ["invalid_solid"]}
    occupied = union_all([solid, *axes.values()])
    prepare(solid)
    check_site(case, occupied, errors)
    check_rooms(rooms, axes, clear, solid, errors)
    check_walls(walls, axes, doors, solid, errors)
    furniture = check_furniture(plan["furniture"], rooms, clear, errors)
    anchors = {r["id"] for r in case["project"]["layout_site"]["entrance_anchors"]}
    graph = check_doors(doors, walls, axes, anchors, solid, furniture, errors)
    reached = reachability(graph, rooms, anchors, errors)
    return {
        "ok": not errors,
        "issues": sorted(set(errors)),
        "rooms": total,
        "reachable": reached,
        "spaces": len(rooms),
        "occupied_m2": occupied.area,
        "wall_m2": solid.area,
        "net_m2": sum(g.area for k, g in clear.items() if rooms[k]["kind"] != "corridor"),
        "scope": "client geometry, schedule and physical access; no code compliance",
    }


def hinge_side(door):
    if door["kind"] != "single" or len(door["leaves"]) != 1:
        return None
    pivot = door["leaves"][0]["hinge"]
    a, b = sorted(door["segment"])
    return 0 if dist(pivot, a) < dist(pivot, b) else 1


def check_change(case, previous, current, request):
    """Verify the client's intended change directly, in addition to a full fresh geometry check."""
    result = check(case, current)
    errors = result["issues"]
    old_rooms = {r["id"]: r for r in previous["rooms"]}
    new_rooms = {r["id"]: r for r in current["rooms"]}
    keys = ("name", "group", "kind", "box", "clear", "target")
    same = [
        k
        for k in old_rooms
        if k in new_rooms and all(old_rooms[k].get(f) == new_rooms[k].get(f) for f in keys)
    ]
    if len(same) != len(old_rooms) or new_rooms.keys() != old_rooms.keys():
        errors.append("room_identity_or_geometry")
    previous_doors = {d["id"]: d for d in previous["doors"]}
    new_doors = {d["id"]: d for d in current["doors"]}
    key = request["door_id"]
    old, new = previous_doors[key], new_doors.get(key)
    if not new or request["room_id"] not in new["spaces"] or set(new["spaces"]) != set(old["spaces"]):
        errors.append("changed_connection:" + key)
    elif request["action"] == "widen":
        if new["clear_width"] <= old["clear_width"] + EPS or new["width"] <= old["width"] + EPS:
            errors.append("not_wider:" + key)
    elif request["action"] == "sliding":
        if new["kind"] != "sliding":
            errors.append("not_sliding:" + key)
    elif request["action"] == "reverse":
        if {hinge_side(old), hinge_side(new)} != {0, 1}:
            errors.append("not_reversed:" + key)
    else:
        raise ValueError(request["action"])
    changed = sorted(
        k for k in previous_doors.keys() | new_doors.keys() if previous_doors.get(k) != new_doors.get(k)
    )
    return dict(result, ok=not errors, rooms_preserved=len(same), doors_changed=changed)
