"""Repartition hall frontages and service banks from explicit, reviewed spatial requests."""

from copy import deepcopy

import shapely as sh

from tools.layout12.compose import passage
from tools.layout17.topology import intent
from tools.layout_geometry.audit import fingerprint

from .geometry import issue_rows


def shift(row, axis, amount):
    for i in (axis, axis + 2):
        row["box"][i] = round(row["box"][i] + amount, 6)


def access_lane(rooms, hall_id, targets, width, inset, trim, connect=False):
    """Open the affected rooms onto a physically separate aisle alongside the intact waiting room."""
    hall = rooms[hall_id]
    group = hall["group"]
    face = hall["box"]
    key = group + ":access"
    if key in rooms:
        raise ValueError("existing_lane:" + key)
    rows = [rooms[k] for k in targets]
    if not rows or any(r.get("via") != hall_id for r in rows):
        raise ValueError("no_direct_wait_face:" + hall_id)
    # Affected rooms must form one contiguous bank against the same edge of the waiting room.
    sides = [i for i in range(4) if all(abs(r["box"][(i+2)%4] - face[i]) < 1e-5 for r in rows)]
    if len(sides) != 1:
        raise ValueError("different_frontages:" + hall_id)
    i = sides[0]
    axis, sign = i % 2, (-1 if i < 2 else 1)
    tangent = 1 - axis
    limits = [min(r["box"][tangent] for r in rows), max(r["box"][tangent+2] for r in rows)]
    if any(abs(a-b) > 1e-5 for a, b in zip(limits, face[tangent::2])):
        raise ValueError("incomplete_wait_bank:" + hall_id)
    moved = []
    if inset:
        # Reclaim depth only on this bay. certify() checks every editable range and locked area.
        other_side = (i + 2) % 4
        for row in rooms.values():
            if row.get("via") == hall_id and abs(row["box"][i] - face[other_side]) < 1e-5:
                row["box"][i] = round(row["box"][i] - sign * inset, 6)
                moved.append(row["id"])
        shift(hall, axis, -sign * inset)
        face[i] = round(face[i] - sign * .3, 6)
    for row in rows:
        shift(row, axis, sign * (width - (inset + .3 if inset else 0)))
        if inset:
            row["box"][i] = round(row["box"][i] - sign * .45, 6)
        row["via"] = key
        moved.append(row["id"])
    lane = face.copy()
    lane[(i + 2) % 4] = face[i]
    lane[i] = round(face[i] + sign * width, 6)
    # A remaining through-trip may be taking the hall to reach the branch. Aim for a
    # 1.77 m shared edge so the normal junction builder (minimum 1.7 m) can open it.
    branch = rooms.get(group + ":branch")
    step_in = 0
    if connect and branch:
        edge = branch["box"][i]
        step_in = round(1.77 - sign * (edge - face[i]), 6)
        if not 0 < step_in <= .9:
            raise ValueError("no_branch_adjustment:" + hall_id)
        for row in rooms.values():
            opposite = (i + 2) % 4
            if row.get("via") == branch["id"] and abs(row["box"][opposite] - edge) < 1e-5:
                row["box"][opposite] = round(edge + sign * step_in, 6)
                moved.append(row["id"])
        branch["box"][i] = round(edge + sign * step_in, 6)
        moved.append(branch["id"])
    # A central waiting area has a front passage. Extend it to reach the new aisle.
    front = rooms.get(group + ":front")
    if front:
        edge = front["box"][i]
        step = lane[i] - edge
        for row in rooms.values():
            if row.get("via") == front["id"] and abs(row["box"][(i+2)%4] - edge) < 1e-5:
                shift(row, axis, step)
                row["box"][i] = round(row["box"][i] - sign * trim, 6)
                moved.append(row["id"])
        front["box"][i] = lane[i]
    rooms[key] = passage(key, group + "诊室接入廊", lane) | {"part": hall["part"]}
    return {"kind": "access", "hall": hall_id, "rooms": moved, "aisle": key, "width": width,
            "inset": inset, "trim": trim, "junction": step_in}


def service_order(rooms, target, door):
    """Place the waste room at the discharge end. Preserve every individual room dimension."""
    waste = rooms[target]
    rail_id = waste["via"]
    if rail_id != door["spaces"][0] or waste["kind"] != "waste_handling":
        raise ValueError("nonlocal_discharge:" + target)
    rail = rooms[rail_id]["box"]
    axis = 0 if rail[2]-rail[0] > rail[3]-rail[1] else 1
    bank = sorted([r for r in rooms.values() if r.get("via") == rail_id and r.get("sector") == "rear"],
                  key=lambda r: r["box"][axis])
    if not bank or waste not in bank or any(abs(l["box"][axis+2] - r["box"][axis]) > 1e-5
                                             for l, r in zip(bank, bank[1:])):
        raise ValueError("irregular_service_bank:" + target)
    start = bank[0]["box"][axis]
    end = bank[-1]["box"][axis+2]
    terminal = sum(p[axis] for p in door["segment"]) / 2
    near = 0 if abs(terminal-start) < abs(terminal-end) else -1
    if bank[near] == waste:
        raise ValueError("already_at_exit:" + target)
    order = list(reversed(bank))
    for row in order:
        shift(row, axis, start-row["box"][axis])
        start = row["box"][axis+2]
    return {"kind": "service", "rail": rail_id, "exit": door["id"], "waste": target,
            "order": [r["id"] for r in order]}


def rebuild(approved, organization, original, lanes, transfers, width=2.7, inset=0, trim=0, connect=()):
    rooms = {r["id"]: deepcopy(r) for r in original["rooms"]}
    doors = {d["id"]: d for d in original["doors"]}
    edits = []
    for transfer in transfers:
        edits.append(service_order(rooms, transfer["target"], doors[transfer["exit"]]))
    for hall, targets in lanes.items():
        edits.append(access_lane(rooms, hall, targets, width, inset, trim, hall in connect))
    for r in rooms.values():
        for key in ("clear", "net", "seats", "approach", "function_zone"):
            r.pop(key, None)
    shapes = [sh.box(*r["box"]) for r in rooms.values()]
    if sh.union_all(shapes).area < sum(g.area for g in shapes) - 1e-5:
        raise ValueError("occupied_frontage")
    pins = [tuple(round(s, 6) for s in sh.box(*c["box"]).centroid.coords[0])
            for c in original["grid"]["columns"]]
    g = intent(approved, organization["weights"])
    result = issue_rows(approved, g, list(rooms.values()), pins, original["growth"])
    p = result["plan"]
    p["parent"] = fingerprint(original)
    p["revision"] = original["revision"] + 1
    p.pop("digest")
    p["digest"] = fingerprint(p)
    result["edits"] = edits
    return result


def eligible_repairs(plan, repair):
    """Test each independent edit against the original. Retain all original review tasks."""
    rooms = {r["id"]: r for r in plan["rooms"]}
    doors = {r["id"]: r for r in plan["doors"]}
    lanes, transfers, deferred = {}, [], []
    for action in repair["transfers"]:
        try:
            service_order(deepcopy(rooms), action["target"], doors[action["exit"]])
        except ValueError as exc:
            deferred.append(str(exc))
        else:
            transfers.append(action)
    for hall, targets in repair["lanes"].items():
        direct = [t for t in targets if rooms[t].get("via") == hall]
        deferred.extend("no_direct_wait_face:" + t for t in targets if t not in direct)
        if not direct:
            continue
        try:
            access_lane(deepcopy(rooms), hall, direct, 2.7, 0, 0)
        except ValueError as exc:
            deferred.append(str(exc))
        else:
            lanes[hall] = direct
    return repair | dict(lanes=lanes, transfers=transfers, deferred=deferred)
