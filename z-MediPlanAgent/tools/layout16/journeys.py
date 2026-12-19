"""Measure trips at the actual service point. Columns, doors and fixtures are obstacles."""

from collections import defaultdict
from itertools import pairwise
from math import dist
from statistics import mean

import shapely as sh

from tools.layout12.review_routes import build_networks


def paths(plan, clear):
    rooms = {r["id"]: r for r in plan["rooms"]}
    obstacles = [sh.box(*r["box"]) for r in plan["grid"]["columns"]]
    tree = sh.STRtree(obstacles)
    elements = list(plan["furniture"])
    for k, r in rooms.items():
        for i in sorted(tree.query(sh.box(*r["clear"]), predicate="dwithin", distance=0.65)):
            elements.append({"room_id": k, "box": obstacles[i].buffer(0.441).bounds})
    nets = build_networks(plan["project"], rooms, plan["doors"], elements, clear["entries"])
    return nets, sh.union_all([o.buffer(0.44999, join_style="mitre") for o in obstacles])


def reroute(graph, avoid):
    # Shortest path with a cost per entrance into a sensitive space. Lengths are remeasured below.
    graph.results.clear()
    for a, b, w in graph.graph.edges(data=True):
        if isinstance(a, tuple) and isinstance(b, tuple) and a[0] != b[0] and b[0] in avoid:
            w["weight"] += avoid[b[0]]


def conflict(lines):
    shared = {}
    for role, others in {
        "patient": ["staff", "waste", "logistics", "emergency", "inpatient"],
        "waste": ["logistics", "staff", "emergency", "inpatient"],
        "emergency": ["inpatient", "logistics"],
    }.items():
        if not lines[role]:
            continue
        for other in others:
            if not lines[other]:
                continue
            a, b = lines[role], lines[other]
            cut = sh.union_all(a).intersection(sh.union_all(b))
            shared[role + "-" + other] = {
                "shared_m": round(cut.length, 2),
                "contacts": sum(p.geom_type == "Point" for p in sh.get_parts(cut)),
                "pairs": int(sum(sh.intersects(sh.union_all(b), a))),
                "of": len(a),
            }
    return shared


def journeys(plan, clear, case):
    entries = clear["entries"]
    rooms = {r["id"]: r for r in plan["rooms"]}
    uses = defaultdict(list)
    for k, r in rooms.items():
        uses[r.get("use")].append(k)
    nets, shadow = paths(plan, clear)
    errors = []
    trips = defaultdict(list)

    def required(use, group=None):
        matches = [k for k in uses[use] if group is None or rooms[k]["group"] == group]
        if not matches:
            errors.append("missing:" + use + "/" + str(group))
        return matches[0] if matches else None

    def record(role, g, stops, goal):
        if None in stops:
            return
        t = g.itinerary(stops, goal)
        if not t:
            errors.append(f"no_path:{role}/{goal}")
            return
        t["length_m"] = round(sum(dist(a, b) for a, b in pairwise(t["points"])), 4)
        if shadow.intersects(sh.LineString(t["points"])):
            errors.append(f"post:{role}/{goal}")
        trips[role].append(t)
        return t

    main = next(k for k, v in entries.items() if v["primary"] and v["role"] == "patient")
    public = nets["patient"][main]
    reg = required("registration")
    pickup = required("counter") if case["pharmacy"] else None
    reach = []
    for t in clear["routes"]["patient"]:
        start, hall, key = t["stops"][:3]
        g = nets["patient"][start]
        exam = required("exam", rooms[key]["group"])
        stops = [start, reg, hall, key, exam, reg]
        if pickup:
            stops.append(pickup)
        record("main_counter", g, stops + [start], key)
        bill = uses["payment"] + uses["insurance"]
        stops[1] = min(
            [reg] + uses["booking"] + uses["payment"], key=lambda k: g.cost(start, k) + g.cost(k, hall)
        )
        stops[5] = min([reg] + bill, key=lambda k: g.cost(exam, k) + g.cost(k, pickup or start))
        record("patient", g, stops + [start], key)
        options = [
            (g.cost(hall, k), k)
            for u in ("registration", "booking", "first_aid", "help", "payment")
            for k in uses[u]
        ]
        cost, service = min(options)
        if cost == float("inf"):
            errors.append("service:" + hall)
        else:
            reach.append({"room": key, "wait": hall, "service": service, "m": round(cost, 3)})
    for role, active, service in (
        (
            "emergency",
            case.get("acute"),
            ["urg_triage", "rescue"] + (["ct"] if case["imaging"] else []) + ["observe"],
        ),
        ("inpatient", case.get("inpatient"), ["admissions", "bed_stage", "bed_lift"]),
    ):
        if not active:
            continue
        starts = [
            k
            for k, v in entries.items()
            if v["role"] == role or role == "emergency" and v["role"] == "ambulance"
        ]
        if not starts:
            errors.append("missing_role:" + role)
        for k in starts:
            stops = [required(u) for u in service]
            record(role, nets["patient"][k], [k, *stops], stops[-1])
    if case.get("vertical") and any(v for k, v in case["vertical"].items() if k != "1"):
        lift = required("lift")
        record("upper", public, [main, reg, lift], lift)
    if case.get("vertical") and not case["compact"]:
        for u in ["parent", "slow", "accessible"] + (["play"] if uses["play"] else []):
            key = required(u)
            record("family", public, [main, key], key)
        for u in (["draw", "specimen"] if case["lab"] else []) + (["ct"] if case["imaging"] else []):
            key = required(u)
            record("diagnosis", public, [main, reg, key, main], key)
    before = clear["routes"]
    baseline = {k: before[k] for k in ("staff", "waste")}
    baseline["logistics"] = [t for t in before["logistics"] if rooms[t["target"]]["kind"] != "waste_handling"]
    sensitive = {
        k: 35
        for k, r in rooms.items()
        if r["kind"] == "hall" or k in ("urgent:door", "transfer:door", "sample:wait")
    }
    dirty = {
        k: 45 for t in baseline["waste"] for k in t["rooms"] if k in rooms and rooms[k]["kind"] == "corridor"
    }
    for role in ("staff", "logistics", "waste"):
        # Don't penalize a shared graph twice in compact buildings without separate exterior doors.
        if len({id(g) for name in ("staff", "logistics", "waste") for g in nets[name].values()}) >= 3:
            for g in nets[role].values():
                reroute(g, sensitive | (dirty if role == "logistics" else {}))
        for old in baseline[role]:
            k = old["stops"][-1 if role == "waste" else 0]
            record(role, nets[role][k], old["stops"], old["target"])

    def stats(routes):
        return {
            role: {
                "count": len(ts),
                "mean_m": round(mean(t["length_m"] for t in ts), 2),
                "max_m": round(max(t["length_m"] for t in ts), 2),
                "through_wait": sum(any(rooms[k]["kind"] == "hall" for k in t["rooms"]) for t in ts),
                "through_public": sum(
                    any(
                        rooms[k]["kind"] in ("hall", "lobby", "vestibule")
                        or rooms[k]["kind"] == "corridor"
                        and rooms[k].get("zone") != "back"
                        for k in t["rooms"]
                    )
                    for t in ts
                ),
            }
            for role, ts in routes.items()
            if ts
        }

    def lines(routes):
        return defaultdict(list, {k: [sh.LineString(t["points"]) for t in ts] for k, ts in routes.items()})

    return {
        "issues": errors,
        "routes": dict(trips),
        "summary": stats(trips),
        "unweighted": stats(baseline),
        "contacts": conflict(lines(trips)),
        "original_contacts": conflict(lines(trips | baseline)),
        "coverage": reach,
        "service_max_m": max((r["m"] for r in reach), default=None),
    }
