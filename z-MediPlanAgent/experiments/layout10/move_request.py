"""Third client review. Request a local exchange only after inspecting the previous delivery."""

from itertools import combinations
from random import Random

from .audit_site import EPS, check

# Rooms serving similar clinical work or staff uses are preferable to arbitrary swaps.
PATIENT = {"consultation", "examination", "treatment", "imaging", "laboratory"}
STAFF = {"office", "staff_support", "storage"}
PREFERRED = (
    {"examination", "treatment"},
    {"office", "staff_support"},
    {"examination", "consultation"},
)
FIXED = {
    "corridor",
    "hall",
    "registration",
    "pharmacy",
    "pharmacy_counter",
    "vertical_core",
    "toilet",
    "waste_handling",
    "sterile_supply",
}


def candidates(plan, required):
    protected = {value for pair in required for value in pair}
    edited = set(plan.get("changes", {}))
    available = sorted(
        (
            r
            for r in plan["rooms"]
            if r["kind"] not in FIXED
            and not r.get("seats")
            and not r.get("minimum_seats")
            and r["id"] not in edited
            and r["target"] is not None
            and not {r["name"], r["id"], r["kind"]} & protected
        ),
        key=lambda r: r["id"],
    )
    for a, b in combinations(available, 2):
        kinds = {a["kind"], b["kind"]}
        if len(kinds) < 2 or a["target"] != b["target"] or abs(a["net"] - b["net"]) > 0.01 + EPS:
            continue
        if a["box"] == b["box"]:
            continue
        rank = (a["group"] != b["group"], kinds not in PREFERRED, not (kinds <= PATIENT or kinds <= STAFF))
        yield rank, a, b


def draw(seed: str, plan: dict, required=()):
    """Choose two existing rooms. Never alter a plan to make it eligible."""
    options = list(candidates(plan, required))
    if not options:
        raise ValueError("No eligible equal-area pair with distinct functions in the delivered plan")
    best = min(rank for rank, a, b in options)
    a, b = Random(seed).choice([(a, b) for rank, a, b in options if rank == best])
    request = (
        f"试用后想调整房间位置。请把{a['group']}的{a['name']}（{a['id']}）"
        f"和{b['group']}的{b['name']}（{b['id']}）对调。"
        "两间的编号、功能和目标净面积随房间保留，按新位置复核门、家具与通行。"
        "其余房间不要移位，上次调整的门请保持现状。"
    )
    return {"request": request, "first_id": a["id"], "second_id": b["id"], "seed": seed}


def verify(case, previous, current, request):
    """Check the immediate predecessor, room identity, exchanged footprints and all previous edits."""
    result = check(case, current)
    issues = result["issues"]
    before = {r["id"]: r for r in previous["rooms"]}
    after = {r["id"]: r for r in current["rooms"]}
    x, y = request["first_id"], request["second_id"]
    swap = {x: y, y: x}
    if not any({a["id"], b["id"]} == {x, y} for _, a, b in candidates(previous, case.get("required", ()))):
        issues.append("ineligible_exchange")
    if previous.get("digest") is None or current.get("parent") != previous["digest"]:
        issues.append("wrong_parent")
    if current.get("revision") != previous["revision"] + 1:
        issues.append("wrong_revision")
    if before.keys() != after.keys():
        issues.append("room_ids")
    moved = []
    for key, room in before.items():
        if key not in after or swap.get(key, key) not in before:
            continue
        new = after[key]
        if any(room.get(k) != new.get(k) for k in ("group", "name", "kind", "target")):
            issues.append("identity:" + key)
        destination = before[swap.get(key, key)]
        if any(new[k] != destination[k] for k in ("box", "clear")):
            issues.append("position:" + key)
        if new["box"] != room["box"]:
            moved.append(key)
    if sorted(moved) != sorted((x, y)):
        issues.append("wrong_exchange")
    prior = previous.get("changes", {})
    if any(current.get("changes", {}).get(rid) != value for rid, value in prior.items()):
        issues.append("missing_previous_request")
    old_doors = {d["id"]: d for d in previous["doors"] if set(d["spaces"]) & set(prior)}
    new_doors = {d["id"]: d for d in current["doors"] if set(d["spaces"]) & set(prior)}
    for rid in prior:
        if not any(rid in d["spaces"] and d["kind"] != "window" for d in old_doors.values()):
            issues.append("missing_previous_door:" + rid)
    if new_doors != old_doors:
        issues.append("previous_door_changed")
    return dict(
        result,
        ok=not issues,
        moved=sorted(moved),
        prior_doors=sorted(old_doors),
        rooms_preserved=len(before.keys() & after.keys()) - len(moved),
    )
