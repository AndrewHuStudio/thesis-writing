"""From docked axes to measured rooms. Audit against the original schedule every time."""

from copy import deepcopy

import shapely as sh

from tools.layout14.city import move
from tools.layout14.framework import certify
from tools.layout16.detail import arrange
from tools.layout17.generate import check, controlled, rear
from tools.layout17.measure import facts, mass
from tools.layout17.tiles import Pose
from tools.layout17.topology import scheme, zone
from tools.layout_geometry.audit import fingerprint

from .clinic import arrange_unit


def join(pods, item):
    poses = [Pose(**p) for p in item["poses"]]
    edges = {}
    for p in poses:
        if p.reach < 0 and p.host != "entry":
            edge = sh.LineString([p.pt(0, 0), p.pt(pods[p.key].length, 0)])
            edges.setdefault(p.host, []).append(edge)
    rows, pins = [], []
    for p in poses:
        block, posts = p.materialize(pods[p.key], "walk:" + p.host)
        rows.extend(r | {"part": p.key} for r in block)
        for x, y in posts:
            if any(e.distance(sh.Point(x, y)) < 1e-5 for e in edges.get(p.key, ())):
                continue
            if not any(abs(x - a) < 1.64 and abs(y - b) < 1.64 for a, b in pins):
                pins.append((x, y))
    return move(rows, pins, item["dx"], item["dy"])


def issue(c, g, pods, item, clinical):
    built = dict(pods)
    for group, (unit, _) in clinical.items():
        built[group] = unit
    rows, pins = join(built, item)
    return issue_rows(c, g, rows, pins, item)


def issue_rows(c, g, rows, pins, item):
    """Issue both initial placements and locally revised banks through the same checks."""
    current = certify(c, rows)
    org = scheme(g)
    assignments = {}
    rear(org, rows, assignments)
    site = current["project"]["layout_site"]
    site["entrance_anchors"] = deepcopy(org["entrances"])
    for a in site["entrance_anchors"]:
        if a["id"] in assignments:
            a["first"] = assignments[a["id"]]
    params = {k: item[k] for k in ("turn", "pitch", "dx", "dy", "seed")}
    params.update(form="adaptive", reverse=[])
    plan = arrange(current, rows, pins, params)
    if c["acute"] and c["imaging"]:
        # The Layout16 spine was called west:walk. Detect the actual shared public edge instead.
        public = {
            r["id"]
            for r in plan["rooms"]
            if r["kind"] == "corridor"
            and r.get("zone") != "back"
            and r["id"] not in {"urgent:door", "imaging:link"}
        }
        plan["doors"] = [
            d
            for d in plan["doors"]
            if not ("urgent:route" in d["spaces"] and (set(d["spaces"]) - {"urgent:route"}) & public)
        ]
    controlled(plan)
    plan.update(version="Layout18", growth=item)
    for r in plan["rooms"]:
        r["function_zone"] = zone(r)
    result = check(c, current, org, plan)
    plan.update(metrics=result["report"]["metrics"], issues=result["issues"])
    plan["digest"] = fingerprint(plan)
    if result["ok"]:
        result["facts"] = facts(result)
    return result


def variants(pods, case, g, local):
    choices = {}
    for key in g["clinical"]:
        choices[key] = {"original": (pods[key], {"split": False, "changes": []})}
        for mode in ("front", "middle"):
            unit = deepcopy(pods[key])
            details = arrange_unit(
                unit,
                case,
                case["precedents"][key],
                local.get(key, {}).get("pairs", []),
                interior=mode == "middle",
            )
            if mode == "front" or details["split"]:
                choices[key][mode] = unit, details
    return choices


def exposure(p):
    """Actual windows with 6 m unobstructed outward normal. Not a daylight simulation."""
    body = mass(p)
    walls = {w["id"]: w for w in p["walls"]}
    rooms = {r["id"]: r for r in p["rooms"]}
    rays = []
    for w in p["windows"]:
        line = sh.LineString(w["segment"])
        a, b = line.centroid.coords[0]
        x, y, u, v = rooms[w["room"]]["box"]
        dx, dy = walls[w["wall"]]["normal"]
        if dx * (a - (x + u) / 2) + dy * (b - (y + v) / 2) < 0:
            dx, dy = -dx, -dy
        test = sh.LineString([(a + dx * 0.17, b + dy * 0.17), (a + 6 * dx, b + 6 * dy)])
        rays.append({"room": w["room"], "axis": list(test.coords), "clear": not test.intersects(body)})
    result = {}
    for kind in ("consultation", "office", "hall", "treatment", "observation"):
        keys = {k for k, r in rooms.items() if r["kind"] == kind}
        visible = {r["room"] for r in rays if r["clear"]} & keys
        windows = {r["room"] for r in rays} & keys
        result[kind] = {
            "count": len(keys),
            "window": len(windows),
            "open": len(visible),
            "missing": sorted(keys - windows),
            "obstructed": sorted(windows - visible),
        }
    return {"by_use": result, "rays": rays}


def turn_outward(pods, item, clinical):
    """Inspect both side faces after neighbours have docked, before doors are placed."""
    poses = [Pose(**p) for p in item["poses"]]
    result = {}
    for p in poses:
        if p.key not in clinical:
            continue
        unit, rec = clinical[p.key]
        obstacles = [box for q in poses if q.key != p.key for box in q.boxes(pods[q.key])]
        benefits = []
        for flip in (False, True):
            visible = 0
            for r in unit.rows:
                x, y, u, v = r["box"]
                if r["kind"] != "consultation" or x > 1e-6:
                    continue
                a, b = (unit.length, unit.length + 6) if flip else (-6, 0)
                i, j, k, l = p.rect(a, y + 0.65, b, v - 0.65)
                if not any(
                    min(k, r1) > max(i, x1) and min(l, t1) > max(j, y1) for x1, y1, r1, t1 in obstacles
                ):
                    visible += 1
            benefits.append(visible)
        if benefits[1] > benefits[0]:
            unit = deepcopy(unit)
            unit.rows, unit.pins = move(unit.rows, unit.pins, unit.length, 0, 2, True)
        result[p.key] = (unit, rec | {"side_counts": benefits, "mirrored": benefits[1] > benefits[0]})
    return result
