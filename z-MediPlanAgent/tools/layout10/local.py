"""Exchange two compatible assignments in an already delivered plan."""

from copy import deepcopy

from tools.layout_geometry.audit import fingerprint

from .doors import COUNTERS
from .search import detail


def exchange(project, plan, first_id, second_id, required=()):
    if plan["digest"] != fingerprint({k: v for k, v in plan.items() if k != "digest"}):
        raise ValueError("Corrupt parent")
    if first_id == second_id:
        raise ValueError("Expected two distinct rooms")
    rooms = deepcopy(plan["rooms"])
    index = {r["id"]: r for r in rooms}
    if first_id not in index or second_id not in index:
        raise ValueError("Unknown room")
    a, b = index[first_id], index[second_id]
    for room in (a, b):
        if (
            room["id"] in plan["changes"]
            or room["kind"] in COUNTERS | {"hall", "corridor", "pharmacy"}
            or room.get("via")
            or any(room["name"] in pair for pair in required)
        ):
            raise ValueError("Protect approved neighbours, access and past alterations")
    if a["target"] != b["target"] or a["kind"] == b["kind"]:
        raise ValueError("Use compatible areas and different functions")
    for field in ("box", "clear", "net"):
        a[field], b[field] = b[field], a[field]
    return detail(project, rooms, plan["params"], required, plan["changes"], plan)
