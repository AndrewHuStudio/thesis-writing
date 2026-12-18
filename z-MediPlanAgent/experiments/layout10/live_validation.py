"""Blind retesting after an agent's delivery. The solver never sees expected edit answers."""

from .audit_site import check, check_change
from .test_agent import BANDS, GROUPS, SERVICES, change


def handover(snapshot):
    rev, study, stale = snapshot["study"]
    number, selection, obsolete = snapshot["selection"]
    reviewed, review, superseded = snapshot["review"]
    if not reviewed or not rev or not number or any((stale, obsolete, superseded)):
        raise ValueError("No current reviewed handover")
    if review["verdict"] != "accept" or review["issues"] or selection["sources"]["study"] != rev:
        raise ValueError("No accepted design")
    plan = study["plans"][selection["candidate"] - 1]
    return plan, {"study": rev, "selection": number, "review": reviewed, "digest": selection["digest"]}


def next_request(snapshot, seed, move=False):
    previous, parent = handover(snapshot)
    if move:
        from .move_request import draw

        task = draw(seed, previous, snapshot["organization"][1]["required"])
    else:
        task = change(seed, previous)
    return task, {
        "request": task["request"],
        "parent": parent,
        "base": previous,
        "sources": snapshot["study"][1]["sources"],
    }


def edit_check(task, parent, plan, errors):
    def room_signature(p):
        return {r["id"]: (r["name"], r["group"], r["kind"], r["box"]) for r in p["rooms"]}

    previous = {d["id"]: d for d in parent["doors"]}
    current = {d["id"]: d for d in plan["doors"]}
    changed = sorted(k for k in previous.keys() | current.keys() if previous.get(k) != current.get(k))
    fixed = room_signature(parent) == room_signature(plan)
    if not fixed:
        errors.append("unexpected_room_change")
    if changed != [task["door_id"]]:
        errors.append("wrong_affected_doors")
    original = previous[task["door_id"]]
    door = current.get(task["door_id"])
    if not door or task["room_id"] not in door["spaces"]:
        errors.append("lost_requested_door")
    else:
        matches = {
            "widen": door["clear_width"] > original["clear_width"] + 0.001,
            "reverse": (
                door["kind"] == "single"
                and door["reverse"] != original["reverse"]
                and door["leaves"][0]["hinge"] != original["leaves"][0]["hinge"]
            ),
            "sliding": door["kind"] == "sliding" and bool(door["sliders"]),
        }
        if not matches[task["action"]]:
            errors.append("intent_not_met")
    return {"unchanged_rooms": fixed, "changed_doors": changed, "before": original, "after": door}


def validate(case, snapshot, *, task=None, order=None):
    plan, parent = handover(snapshot)
    move = bool(task and "first_id" in task)
    if move:
        from .move_request import verify

        verdict = verify(case, order["base"], plan, task)
    else:
        verdict = check_change(case, order["base"], plan, task) if task else check(case, plan)
    errors = verdict["issues"]
    low, high = BANDS[case["scale"]]
    if not low <= verdict.get("rooms", 0) <= high:
        errors.append("physical_room_count")
    if case["level"] == "B":
        groups = {r["group"] for r in plan["rooms"] if r["kind"] == "consultation"}
        functions = {r["kind"] for r in plan["rooms"]}
        if set(SERVICES[: GROUPS[case["scale"]]]) - groups:
            errors.append("missing_department")
        if not {"laboratory", "pharmacy_counter"} <= functions:
            errors.append("missing_service")
    if task and not move:
        verdict["edit"] = edit_check(task, order["base"], plan, errors)
    verdict.update(ok=not errors, version=parent)
    return verdict, plan
