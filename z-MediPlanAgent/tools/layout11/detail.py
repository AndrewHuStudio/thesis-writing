"""Detail free frontage junctions with Layout10 walls, openings, fixtures and measured paths."""

from copy import deepcopy

from shapely import LineString, Polygon, box
from shapely.geometry import shape

from tools.layout10.doors import conflicts, opening
from tools.layout10.review import check
from tools.layout10.search import alignment, connections, score
from tools.layout10.walls import junctions, network, solids
from tools.layout_geometry.audit import fingerprint

from . import VERSION


def rear_access(indexed, walls, doors, furniture):
    """Optional controlled doctor door. Never used by the patient portal graph."""
    from collections import defaultdict

    from experiments.layout10.clearance import clear

    local = defaultdict(list)
    for f in furniture:
        local[f["room_id"]].append(f)
    occupied = defaultdict(list)
    for d in doors:
        occupied[d["spaces"][0]].append(d)
    for w in walls:
        if len(w["spaces"]) != 2 or w["length"] < 2.7:
            continue
        pair = sorted(w["spaces"], key=lambda k: indexed[k]["kind"] == "corridor")
        a, b = pair
        r = indexed[a]
        if r["kind"] != "consultation" or indexed[b]["kind"] != "corridor" or not r.get("via"):
            continue
        if indexed[r["via"]]["kind"] != "hall" or len(occupied[a]) != 1:
            continue
        obstacles = [box(*f["box"]) for f in local[a]]
        obstacles.extend(Polygon(l["sweep"]) for d in occupied[a] for l in d["leaves"])
        if not local[a]:
            continue
        for offset, reverse in (
            (0.36, False),
            (w["length"] - 1.56, True),
            ((w["length"] - 1.2) / 2, False),
        ):
            d = opening(w, pair, "single", offset, 1.2, "staff", "B-" + a, reverse)
            swept = Polygon(d["leaves"][0]["sweep"])
            if any(swept.intersects(obj) for obj in obstacles):
                continue
            if LineString(d["segment"]).distance(LineString(occupied[a][0]["segment"])) < 0.3:
                continue
            model = {
                "rooms": [r, indexed[b]],
                "doors": [*occupied[a], *occupied[b], d],
                "furniture": local[a],
            }
            if any(v[0] == a or v[-1] == d["id"] for v in clear(model, 0.9)):
                continue
            occupied[a].append(d)
            doors.append(d)
            break


def detail(project, rooms, params, required, changes=None, parent=None):
    t = params["inner"]
    walls = network(rooms, t, params["outer"])
    indexed = {r["id"]: r for r in rooms}
    # Staggered fronts may touch at a short return. Keep the wall intact there.
    # The regular connectivity audit must still reach every destination.
    hosts = [
        w
        for w in walls
        if not (
            len(w["spaces"]) == 2
            and w["length"] < 1.6
            and all(indexed[k]["kind"] == "corridor" for k in w["spaces"])
        )
    ]
    doors, furniture, issues = connections(indexed, hosts, project, changes or {})
    if params.get("staff_access", True):
        rear_access(indexed, walls, doors, furniture)
    solid = solids(walls, doors)
    clash = conflicts(doors, solid, furniture)
    plan = {
        "version": VERSION,
        "revision": 1 if not parent else parent["revision"] + 1,
        "parent": parent["digest"] if parent else None,
        "params": params,
        "rooms": rooms,
        "changes": changes or {},
        "inset": t / 2,
        "outset": params["outer"] - t / 2,
        "doors": doors,
        "walls": walls,
        "solid": solid,
        "furniture": furniture,
        "nodes": junctions(walls),
    }
    m, extra = check(project, plan, required)
    external = {w["spaces"][0] for w in walls if len(w["spaces"]) == 1 and w["length"] >= 1.8}
    m.update(
        alignment(rooms),
        wall_m2=round(shape(solid).area, 5),
        rooms=sum(r["kind"] not in ("hall", "corridor") for r in rooms),
        net_m2=round(sum(r["net"] for r in rooms if r["target"]), 4),
        staff_entries=sum(d["id"].startswith("B-") for d in doors),
        doors=sum(d["kind"] != "window" for d in doors),
        windows=sum(d["kind"] == "window" for d in doors),
        collisions=len(clash),
        exposed=sum(r["kind"] == "consultation" and r["id"] in external for r in rooms),
    )
    m["score"] = score(m, params["strategy"])
    plan.update(metrics=m, issues=issues + clash + extra)
    plan["digest"] = fingerprint(plan)
    return plan


def change(project, plan, room_id, action, required):
    if plan["digest"] != fingerprint({k: v for k, v in plan.items() if k != "digest"}):
        raise ValueError("Corrupt source")
    if action not in ("reverse", "sliding", "widen"):
        raise ValueError("Invalid edit")
    if not any(
        d["id"].startswith("D-") and d["kind"] == "single" and d["spaces"][0] == room_id
        for d in plan["doors"]
    ):
        raise ValueError("Select an existing single door")
    return detail(
        project,
        deepcopy(plan["rooms"]),
        plan["params"],
        required,
        plan["changes"] | {room_id: action},
        plan,
    )
