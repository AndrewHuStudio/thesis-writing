"""Reassign patient-facing service windows on an issued plan without modifying its audit or portals."""

from itertools import product
from statistics import median

import shapely as sh

from tools.layout12.review_routes import TRANSIT, build_networks
from tools.layout_geometry.shapes import LENGTH_EPS_M

from .check import traces

SERVICES = ("registration", "pharmacy_counter")


def counters(rooms, doors):
    """Use the public side of issued windows. A pharmacy's internal dispensing hatch is not a stop."""
    result = {}
    for key, room in rooms.items():
        if room["kind"] not in SERVICES:
            continue
        contact = [
            (d["id"], endpoint)
            for d in doors
            if d["kind"] == "window" and key in d["spaces"]
            for endpoint in d["spaces"]
            if endpoint != key and rooms[endpoint]["kind"] in TRANSIT
        ]
        if len(contact) != 1:
            raise ValueError("Expected exactly one public service window per counter: " + key)
        window, host = contact[0]
        central = room["group"] == "综合服务"
        if (host == "lobby") != central:
            raise ValueError("Check primary service location: " + key)
        result[key] = {
            "kind": room["kind"],
            "name": room["name"],
            "group": room["group"],
            "host": host,
            "central": central,
            "window": window,
        }
    return result


def column_review(plan, report, routes):
    """Reuse the independent Layout14 centreline and 450 mm proximity checks for these trips only."""
    columns = plan["grid"]["columns"]
    if plan["grid"]["mode"] != "free" and not columns:
        raise ValueError("Incomplete column schedule")
    labels = [c["id"] for c in columns]
    boxes = [sh.box(*c["box"]) for c in columns]
    issues = []
    subset = report | {"routes": {"patient": routes}}
    metrics = traces(subset, labels, boxes, sh.STRtree(boxes), issues)
    return {"ok": not issues, "issues": issues, "columns": len(columns), **metrics}


def best(graph, original, services, blockers):
    """Enumerate all pairs on the original stop template. Ties retain the original pair first."""
    stops = original["stops"]
    if not stops or stops[0] != graph.origin or stops[-1] != graph.origin:
        raise ValueError("Entry mismatch")
    choices = []
    old = []
    for kind, count in zip(SERVICES, (2, 1), strict=True):
        ids = [k for k, v in services.items() if v["kind"] == kind]
        used = [k for k in stops if k in ids]
        if ids and (len(used) != count or len(set(used)) != 1):
            raise ValueError("Inconsistent counter visits: " + kind)
        choices.append(ids or [None])
        old.append(used[0] if used else None)
    goal = original["target"]
    ranked = []
    blocked = missing = 0
    for pair in product(*choices):
        substitutions = dict(zip(old, pair, strict=True))
        updated = [substitutions.get(k, k) for k in stops]
        route = graph.itinerary(updated, goal)
        if not route:
            missing += 1
            continue
        if len(blockers.query(sh.LineString(route["points"]), predicate="intersects")):
            blocked += 1
            continue
        ranked.append(((route["length_m"], pair != tuple(old), pair), route))
    if not ranked:
        raise ValueError(f"No collision-free counter pair on measured paths for {goal}")
    score, route = min(ranked, key=lambda item: item[0])
    return route, {
        "target": goal,
        "valid": len(ranked),
        "column_blocked": blocked,
        "unreachable": missing,
        "changed": score[1],
    }


def optimize(plan, report, *, graphs=None):
    """Return full itineraries for a fixed plan. Only registration/billing and pickup may change."""
    if not report["ok"] or plan.get("issues"):
        raise ValueError("Service optimization needs an accepted drawing")
    rooms = {r["id"]: r for r in plan["rooms"]}
    if graphs is None:
        graphs = build_networks(plan["project"], rooms, plan["doors"], plan["furniture"], report["entries"])[
            "patient"
        ]
    services = counters(rooms, plan["doors"])
    blockers = sh.STRtree(
        [sh.box(*c["box"]).buffer(-LENGTH_EPS_M, join_style="mitre") for c in plan["grid"]["columns"]]
    )
    routes, trials = [], []
    goals = {k for k, r in rooms.items() if r["kind"] == "consultation"}
    for ref in report["routes"]["full"]:
        if ref["target"] not in goals or ref["target"] not in ref["stops"]:
            raise ValueError("Invalid or duplicated clinic target")
        goals.remove(ref["target"])
        graph = graphs[ref["stops"][0]]
        route, trial = best(graph, ref, services, blockers)
        routes.append(route)
        trials.append(trial)
    if goals or not routes:
        raise ValueError("Incomplete clinic coverage")
    check = column_review(plan, report, routes)
    if not check["ok"]:
        raise ValueError(f"Optimized route intersects a column: {check['issues'][:3]}")
    lengths = [r["length_m"] for r in routes]
    return {
        "full_m": round(median(lengths), 4),
        "full_max_m": max(lengths),
        "full_count": len(routes),
        "routes": routes,
        "column_review": check,
        "trials": trials,
    }
