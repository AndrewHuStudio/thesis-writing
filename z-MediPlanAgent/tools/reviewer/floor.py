"""Trace formal v1 trips through measured doors, keeping the outdoor approach separate."""

from collections import Counter, defaultdict
from math import dist
from statistics import mean

import shapely as sh

from tools.layout_contract import LAYOUT_KEY, layout_dependencies, require_current
from tools.layout_design import Snapshot, polygon
from tools.layout_geometry.routes import RouteTracer, path_length
from tools.layout_quality import measure
from .findings import findings

ROLES = {"clean_supply": "logistics", "soiled_material": "waste"}
PRIMARY = ("patient", "staff", "logistics", "waste", "emergency")


def trace_trip(row, role, tracer, doors, gates):
    route = row["route"]
    # The topology may describe an exit in the opposite direction.
    outward = role == "waste"
    start, end = route[0] in gates, route[-1] in gates
    if not (start or end):
        return None
    if (outward and not end) or (not outward and not start):
        route = route[::-1]
    traced = tracer.trace(route)
    if traced["status"] != "realized" or len(route) < 2:
        return None
    parts = traced["parts"]
    used = traced["opening_ids"].copy()
    outdoor = [[], []]
    entries = []
    for side, idx in enumerate((0, -1)):
        key = route[idx]
        if key not in gates:
            continue
        entries.append(key)
        internal = doors[used[idx]]
        choices = []
        for gate in gates[key]:
            pair = (internal, gate) if side else (gate, internal)
            part = tracer.part(key, *pair, None)
            if part:
                choices.append((part["length_m"], gate["id"], part))
        if not choices:
            return None
        _, opening, parts[idx] = min(choices)
        approach = doors[opening]["approach"]["points_m"]
        outdoor[side] = approach[-2::-1] if side else approach[:-1]
        used.insert(len(used) if side else 0, opening)
    points = [p for i, part in enumerate(parts) for p in part["points_m"][int(i > 0):]]
    if len(points) < 2 or not path_length(points):
        return None
    full = outdoor[0] + points + outdoor[1]
    target = route[0] if outward else route[-1]
    return dict(role=role, target=target, roomIds=route, entryIds=entries, doorIds=used,
                stops=[route[0], route[-1]], points=points, fullPoints=full,
                indoorM=path_length(points), totalM=path_length(full), flowId=row["flow_id"])


def formal_view(floor, audit):
    rooms = {row["id"]: polygon(row) for row in floor["spaces"]}
    doors = {r["id"]: r for r in audit["openings"] if r["status"] == "valid"}
    gates = defaultdict(list)
    for d in doors.values():
        if d["to_id"] is None and d.get("approach"):
            gates[d["from_id"]].append(d)
    tracer = RouteTracer(rooms, doors)
    routes, skipped = [], []
    for index, row in enumerate(audit["circulation"], 1):
        role = ROLES.get(row["kind"], row["kind"])
        trip = trace_trip(row, role, tracer, doors, gates)
        if trip:
            routes.append(trip | {"id": f"{role}/{index}"})
        else:
            skipped.append(dict(flowId=row["flow_id"], role=role, roomIds=row["route"],
                                reason="缺少可验证的外门端点或连续室内通行路径"))
    spaces = [dict(id=r["id"], name=r["name"], group=r["group_id"], kind=r["type"],
                   points=list(map(list, rooms[r["id"]].exterior.coords))) for r in audit["spaces"]]
    issues = findings({}, routes, {r["id"]: r for r in spaces}, {"missing": [], "obstructed": []},
                      {"m": 0}, lambda coords: list(map(list, coords)), polygons=rooms)
    return dict(routes=routes, rooms=spaces, skipped=skipped, issues=issues,
                access=audit["access"], assignments=audit["entrances"]["assignments"],
                frame={"units": "m", "space": floor["site"]["frame"]},
                planId=floor["delivery"]["geometry_sha256"])


def interactions(view):
    routes = view["routes"]
    paths = {r["id"]: sh.LineString(r["points"]) for r in routes}
    by_role = defaultdict(list)
    for r in routes:
        by_role[r["role"]].append(r)
    results = []
    for a, b in (("patient", "staff"), ("logistics", "waste")):
        if not by_role[a] or not by_role[b]:
            continue
        lines = [sh.union_all([paths[r["id"]] for r in by_role[k]]) for k in (a, b)]
        contact = lines[0].intersection(lines[1])
        affected = [r["id"] for r in by_role[a] + by_role[b] if paths[r["id"]].intersects(contact)]
        results.append(dict(roles=[a, b], sharedM=contact.length, routeIds=affected,
                            geometry=sh.to_geojson(contact) if not contact.is_empty else None))
    return results


def summarize(view):
    by_role = defaultdict(list)
    frequencies, served = Counter(), defaultdict(set)
    for r in view["routes"]:
        r["outdoorM"] = round(r["totalM"] - r["indoorM"], 5)
        chord = dist(r["points"][0], r["points"][-1])
        r["detourRatio"] = round(r["indoorM"] / chord, 3) if chord > 1e-6 else None
        frequencies.update(set(r["roomIds"]))
        for key in r["entryIds"]:
            served[key].add(r["target"])
        by_role[r["role"]].append(r["indoorM"])
    indoor = {role: dict(count=len(lengths), meanM=round(mean(lengths), 3), maxM=round(max(lengths), 3))
              for role, lengths in by_role.items()}
    missing = {role: "没有可核验的完整路径任务" for role in PRIMARY if role not in indoor}
    view.update(indoor=indoor, not_evaluated=missing, frequency=dict(frequencies.most_common()),
                service={k: sorted(v) for k, v in served.items()}, contacts=interactions(view),
                unverified=["人流密度和拥堵", "医疗工艺及规范合规", "设备和人体通行净宽"])
    return view


def build_report(args, read):
    rev = args["floor_revision"]
    floor = require_current(read([LAYOUT_KEY]), LAYOUT_KEY, rev)
    if floor.get("schema_version") == 2:
        from tools.layout18.formal import review

        return summarize(review(read, floor, rev))
    sources = {LAYOUT_KEY: rev, **dict(layout_dependencies(floor))}
    snapshot = Snapshot(read)
    for key, version in layout_dependencies(floor):
        require_current(snapshot.rows, key, version)
    measured = measure(snapshot, floor)
    view = formal_view(floor, measured["audit"])
    return summarize(view) | {"sources": sources, "method": "door-centre/1"}
