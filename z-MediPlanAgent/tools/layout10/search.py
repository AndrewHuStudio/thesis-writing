"""Research application service: explore, test and revise metric plans without changing Core."""

from collections import defaultdict
from copy import deepcopy
from math import log

import shapely as sh
from shapely.geometry import shape

from tools.layout_design import polygon
from tools.layout_geometry.audit import fingerprint

from . import VERSION
from .doors import conflicts, opening, room_doors
from .fitout import furnish
from .location import arrivals, domain, place, position
from .partition import frames, instances
from .review import check
from .walls import junctions, network, solids


def connections(rooms, walls, project, changes):
    hosts = defaultdict(list)
    doors = arrivals(walls, rooms, project)
    for w in walls:
        if len(w["spaces"]) != 2:
            continue
        spaces = w["spaces"]
        halls = [k for k in spaces if rooms[k]["kind"] == "corridor"]
        for k in spaces:
            if rooms[k].get("via") in spaces:
                hosts[k].append(w)
        if len(halls) == 2:
            length = w["length"]
            doors.append(opening(w, spaces, "open", 0.24, length - 0.48, "all", "P-" + w["id"]))
        elif halls:
            hosts[next(k for k in spaces if k not in halls)].append(w)
    furniture, issues = [], []
    for k, r in rooms.items():
        if r["kind"] == "corridor":
            continue
        if not hosts[k]:
            raise ValueError("No corridor host " + k)
        # A room fronts the local passage even if its side also borders a street.
        host = max(
            hosts[k],
            key=lambda w: (
                r.get("via") in w["spaces"],
                any(t.startswith("C") for t in w["spaces"]),
                w["length"],
            ),
        )
        doors.extend(room_doors(r, host, changes.get(k)))
        fixtures, failures = furnish(r, host)
        issues.extend(failures)
        furniture.extend(fixtures)
    for link in project.get("layout_interfaces", []):
        if link["kind"] != "service":
            raise ValueError("Unsupported mandatory interface " + link["id"])
        pair = [link["from_id"], link["to_id"]]
        for w in walls:
            if set(w["spaces"]) == set(pair) and w["length"] >= 1.5:
                doors.append(
                    opening(w, pair, "window", (w["length"] - 0.95) / 2, 0.95, "staff", "I-" + link["id"])
                )
                break
    return doors, furniture, issues


def alignment(rooms):
    """Count pairs of parallel partition ends in adjacent banks or across a local passage."""
    rows = defaultdict(list)
    for r in rooms:
        if r["kind"] == "corridor":
            continue
        x, y, u, v = r["box"]
        for a, b, c, d, axis in ((x, y, u, v, 0), (y, x, v, u, 1)):
            rows[axis, b, d].append((a, c))
    aligned = near = total = 0
    for (axis, y, v), group in rows.items():
        cuts = {a for a, _ in group} & {b for _, b in group}
        for (ax, b, d), other in rows.items():
            if ax != axis or not 0 <= b - v <= 3.25:
                continue
            opposite = {a for a, _ in other} & {b for _, b in other}
            for x in cuts:
                delta = min((abs(x - u) for u in opposite), default=100)
                if delta <= 1.25:
                    total += 1
                    aligned += int(delta < 1e-5)
                    near += int(1e-5 <= delta < 0.42)
    return {"aligned": aligned, "near": near, "opportunities": total}


def detail(project, rooms, params, required, changes=None, parent=None):
    inset, outset = params["inner"] / 2, params["outer"] - params["inner"] / 2
    walls = network(rooms, params["inner"], params["outer"])
    indexed = {r["id"]: r for r in rooms}
    doors, furniture, issues = connections(indexed, walls, project, changes or {})
    solid = solids(walls, doors)
    collisions = conflicts(doors, solid, furniture)
    issues.extend(collisions)
    nodes = junctions(walls)
    plan = {
        "version": VERSION,
        "revision": 1 if not parent else parent["revision"] + 1,
        "parent": parent["digest"] if parent else None,
        "params": params,
        "rooms": rooms,
        "changes": changes or {},
        "inset": inset,
        "outset": outset,
        "doors": doors,
        "walls": walls,
        "solid": solid,
        "furniture": furniture,
        "nodes": nodes,
    }
    metrics, extra = check(project, plan, required)
    issues.extend(extra)
    net = sum(r["net"] for r in rooms if r["target"])
    metrics.update(
        alignment(rooms),
        wall_m2=round(shape(solid).area, 5),
        rooms=sum(r["kind"] not in ("hall", "corridor") for r in rooms),
        net_m2=round(net, 4),
        doors=sum(d["kind"] != "window" for d in doors),
        windows=sum(d["kind"] == "window" for d in doors),
        collisions=len(collisions),
    )
    external = {w["spaces"][0] for w in walls if len(w["spaces"]) == 1 and w["length"] >= 1.8}
    metrics["exposed"] = sum(r["kind"] == "consultation" and r["id"] in external for r in rooms)
    metrics["score"] = score(metrics, params["strategy"])
    plan.update(metrics=metrics, issues=issues)
    plan["digest"] = fingerprint(plan)
    return plan


def score(m, strategy):
    flow = 1.6 if strategy == "flow" else 1
    light = 4 if strategy == "daylight" else 1
    compact = 2 if strategy == "compact" else 1
    return round(
        flow * ((m["patient_m"] or 0) + 0.4 * (m["staff_m"] or 0) + m["approach_m"] * 0.32)
        + compact * (110 * m["traffic_share"] + 28 * (1 - m["compact"]))
        + 1.7 * m["near"]
        - 0.35 * m["aligned"]
        - light * m["exposed"]
        - min(6, m["cycles"])
        + (48 if m["rooms"] >= 80 and not m["cycles"] else 0),
        5,
    )


def solve(
    project, schedule, required=(), strategy="balanced", seed=10, *, inner=0.16, outer=0.24, journal=None
):
    if strategy not in {"balanced", "compact", "flow", "daylight"}:
        raise ValueError("Unknown design strategy")
    if not 0.06 <= inner <= outer <= 0.60:
        raise ValueError("Invalid wall thicknesses")
    land = domain(project)
    sh.prepare(land)
    work = instances(schedule)
    logbook = journal if journal is not None else {}
    logbook.update(seed=seed, frames=0, fit=0, attempts=[])
    if sum(r["target"] for r in work) >= land.area:
        logbook["failure"] = "net_capacity"
        return []
    anchor = project["layout_site"]["entrance_anchors"][0]["point"]
    fixed = [polygon(v) for v in project.get("fixed_objects", [])]
    pool = defaultdict(list)
    for f in frames(work, required, strategy, seed, inner, project):
        logbook["frames"] += 1
        pose = position(f, land, anchor, outer - inner / 2, fixed, strategy == "daylight")
        if not pose:
            continue
        logbook["fit"] += 1
        price = (
            pose[0]
            + 0.42 * f["penalty"]
            + 18 * abs(log(f["width"] / f["height"]))
            + (50 if len(work) >= 80 and f["cols"] < 3 else 0)
            + (0.012 if strategy == "compact" else 0.004) * f["width"] * f["height"]
        )
        if f["recess"] and f["recess"][1] > 0 and strategy == "daylight":
            price -= 45
        pool[f["cols"], f["levels"], bool(f["recess"])].append((price, pose, f))
    ranked = []
    for cases in pool.values():
        for i, (price, pose, f) in enumerate(sorted(cases, key=lambda z: z[0])):
            ranked.append((price + i * 30, pose, f))
    options = []
    for price, pose, f in sorted(ranked, key=lambda z: z[0])[:12]:
        params = {
            "inner": inner,
            "outer": outer,
            "cols": f["cols"],
            "levels": f["levels"],
            "strategy": strategy,
            "pose": pose,
            "seed": seed,
            "source": fingerprint([project, schedule, required]),
            "recess_local": f["recess"],
        }
        row = {"price": price, "params": params}
        logbook["attempts"].append(row)
        try:
            plan = detail(project, place(f, pose, inner / 2), params, required)
        except ValueError as err:
            row.update(rejected=str(err))
            continue
        row.update(issues=plan["issues"], digest=plan["digest"], metrics=plan["metrics"])
        options.append(plan)
        if sum(not p["issues"] for p in options) >= 4:
            break
    return sorted(options, key=lambda p: (len(p["issues"]), p["metrics"]["score"]))[:4]


def revise(project, plan, room_id, action, required=()):
    if plan["digest"] != fingerprint({k: v for k, v in plan.items() if k != "digest"}):
        raise ValueError("Corrupt source")
    if action not in {"widen", "reverse", "sliding"}:
        raise ValueError("Unsupported action")
    if not any(d["kind"] == "single" and d["spaces"][0] == room_id for d in plan["doors"]):
        raise ValueError("Select an existing single-leaf entrance")
    edits = plan["changes"] | {room_id: action}
    return detail(project, deepcopy(plan["rooms"]), plan["params"], required, edits, plan)
