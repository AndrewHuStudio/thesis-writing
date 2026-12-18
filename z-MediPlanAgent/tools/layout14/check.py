"""Additional independent checks over a Layout12-reviewed plan. No geometry or score is modified."""

from collections import Counter

import shapely as sh
from shapely.errors import GEOSException

from experiments.layout10.clearance import clear
from tools.layout10.partition import instances
from tools.layout12.review_routes import CIRCULATION, TRANSIT
from tools.layout_geometry.shapes import AREA_EPS_M2, LENGTH_EPS_M

from .check_form import measure
from .check_grid import geometry, physical


def usable(case, plan, labels, boxes, tree, issues):
    """Count only intersections with finished room floors, never portions concealed by partitions."""
    rows = plan["rooms"]
    rooms = {r["id"]: r for r in rows}
    finished = [sh.box(*r["clear"]) for r in rows]
    blocked = {}
    impact = {}
    if boxes:
        for i, j in zip(*tree.query(finished)):
            overlap = finished[i] & boxes[j]
            if overlap.area > AREA_EPS_M2:
                room = rows[i]["id"]
                blocked.setdefault(room, []).append(overlap)
                impact.setdefault(room, []).append(labels[j])
    losses = {k: sh.union_all(v).area for k, v in blocked.items()}
    schedule = case["schedule"]
    specs = (r for r in schedule for _ in range(r["count"]))
    mins = {r["id"]: s.get("min_area") for r, s in zip(instances(schedule), specs, strict=True)}
    net = Counter()
    for r, poly in zip(rows, finished, strict=True):
        key = r["id"]
        remaining = poly.area - losses.get(key, 0)
        net[r["kind"]] += remaining
        if mins.get(key) is not None and remaining + 0.01 + AREA_EPS_M2 < mins[key]:
            issues.append("column_area:" + key)
    if net["lobby"] + AREA_EPS_M2 < case["project"].get("lobby_min", 0):
        issues.append("column_area:lobby")
    # Reuse the same square, landing and connected stop checks with each floor projection as a blocker.
    errors = []
    if blocked:
        furniture = [f for f in plan["furniture"] if f["room_id"] in blocked]
        furniture.extend(
            {"box": part.bounds, "room_id": k, "kind": "column"}
            for k, pieces in blocked.items()
            for part in pieces
        )
        view = {
            "rooms": [r for r in rows if r["id"] in blocked],
            "doors": plan["doors"],
            "furniture": furniture,
        }
        errors = clear(view, 0.9)
        for key, *detail in errors:
            issues.append("column_clearance:" + "/".join([key, *detail, *sorted(impact[key])]))
    return {
        "column_loss_m2": round(sum(losses.values()), 6),
        "column_traffic_m2": round(sum(v for k, v in losses.items() if rooms[k]["kind"] in TRANSIT), 6),
        "column_in_rooms": len(losses),
        "column_room_losses": {k: round(v, 6) for k, v in sorted(losses.items())},
        "column_clearance": len(errors),
        "usable_net_m2": round(sum(v for kind, v in net.items() if kind not in CIRCULATION), 6),
        "usable_lobby_m2": round(net["lobby"], 6),
    }


def traces(report, labels, boxes, tree, issues):
    if not report.get("ok"):
        return {"column_routes": None, "column_approaches": None, "column_near_routes": None}
    if not report.get("routes", {}).get("patient") or not report.get("entries"):
        raise ValueError("missing measured journeys")
    if not boxes:
        return {"column_routes": 0, "column_approaches": 0, "column_near_routes": 0}
    keys = []
    paths = []
    for role, trips in report["routes"].items():
        if role in {"clean", "waste"}:
            continue  # Subsets of the delivery trace.
        for row in trips:
            keys.append((role, row["target"]))
            paths.append(sh.LineString(row["points"]))
    number = len(paths)
    for key, arrival in report["entries"].items():
        keys.append(("approach", key))
        paths.append(sh.LineString(arrival["approach"]))
    # The square test allows an alternative path. Also check the actual centreline issued on the sheet.
    inner = [g.buffer(-LENGTH_EPS_M, join_style="mitre") for g in boxes]
    blocked = set()
    near = set()
    for i, j in zip(*tree.query(paths, predicate="dwithin", distance=0.45)):
        if inner[j].intersects(paths[i]):
            blocked.add(i)
            role, key = keys[i]
            issues.append(f"column_route:{labels[j]}/{role}/{key}")
        elif boxes[j].distance(paths[i]) < 0.45 - LENGTH_EPS_M:
            near.add(i)
    return {
        "column_routes": sum(1 for i in blocked if i < number),
        "column_approaches": sum(1 for i in blocked if i >= number),
        "column_near_routes": len(near - blocked),
    }


def inspect(case, plan, report):
    """Pass an unedited Layout12 audit result. Missing grid is the historical uncolumned baseline."""
    issues = list(report.get("issues", []))
    if not report.get("ok") and not issues:
        issues.append("layout12_review_failed")
    metrics = {"warnings": []}
    try:
        mass = sh.union_all([sh.box(*r["box"]) for r in plan["rooms"]])
        if mass.is_empty or not mass.is_valid:
            raise ValueError("empty or invalid mass")
        metrics.update(measure(case, plan, mass))
        values, labels, boxes, tree = geometry(plan, mass, issues)
        metrics.update(values)
        metrics.update(physical(plan, labels, boxes, tree, issues))
        metrics.update(usable(case, plan, labels, boxes, tree, issues))
        metrics.update(traces(report, labels, boxes, tree, issues))
        for field in (
            "grid_missing",
            "grid_short_spans",
            "grid_long_spans",
            "grid_breaks",
            "column_traffic_m2",
            "column_loss_m2",
            "column_near_routes",
            "gap_inner_unfixed_m2",
            "gap_outer_narrow_m2",
            "offsets",
            "row6_rooms",
        ):
            if metrics[field]:
                metrics["warnings"].append(field)
    except (
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        AttributeError,
        OverflowError,
        GEOSException,
        StopIteration,
    ) as exc:
        issues.append(f"invalid_column_geometry:{type(exc).__name__}:{exc}")
    return {"ok": not issues, "issues": sorted(set(issues)), "metrics": metrics}
