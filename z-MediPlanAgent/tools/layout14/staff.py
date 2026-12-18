"""Route staff and waste through already issued staff doors, subject to an explicit walking budget."""

import shapely as sh

from tools.layout10.routes import Aisles, PortalGraph
from tools.layout12.review_routes import CIRCULATION

from .service import column_review


def divert(plan, report, role, extra_m=12.0):
    """Same origin, destination and role. Paths without an affordable bypass stay in the count."""
    if not report.get("ok") or role not in {"staff", "waste"} or extra_m < 0:
        raise ValueError("Expected reviewed geometry, staff or waste, and a nonnegative detour")
    original = report["routes"][role]
    forbidden = {"hall", "lobby"} if role == "waste" else {"hall"}
    avoid = {r["id"] for r in plan["rooms"] if r["kind"] in forbidden}
    rooms = {r["id"]: r | {"kind": "corridor"} if r["kind"] in CIRCULATION else r for r in plan["rooms"]}
    doors = plan["doors"]
    aisles = Aisles(rooms, plan["furniture"], doors)
    banned = set(plan["project"].get("prohibited_transit", [])) | avoid
    blocks = [sh.box(*c["box"]) for c in plan["grid"]["columns"]]
    tree = sh.STRtree(blocks)
    graphs = {}
    used = []
    rows = []
    for trip in original:
        if not avoid.intersection(trip["rooms"]):
            continue
        start = trip["stops"][0 if role == "staff" else -1]
        if start not in graphs:
            access = "staff" if role == "staff" else "logistics"
            graphs[start] = PortalGraph(access, rooms, doors, start, aisles, banned)
        g = graphs[start]
        g.search(start)
        path = g.itinerary(trip["stops"], trip["target"])
        record = {"target": trip["target"], "original_m": trip["length_m"], "selected": False}
        if path is None:
            record.update(reason="no_bypass")
        else:
            if avoid.intersection(path["rooms"]):
                raise ValueError("Bypass used a restricted room")
            delta = round(path["length_m"] - trip["length_m"], 4)
            if delta < -0.001:
                raise ValueError("Unrestricted route should be a shortest path")
            record.update(extra_m=delta)
            if len(tree.query(sh.LineString(path["points"]), predicate="intersects")):
                record.update(reason="column")
            elif delta > extra_m:
                record.update(reason="over_budget")
            else:
                used.append(path)
                record.update(selected=True)
        rows.append(record)
    diverted = {t["target"]: t for t in used}
    verified = [diverted.get(t["target"], t) for t in original]
    if not verified:
        raise ValueError("Missing trips for " + role)
    return {
        "role": role,
        "limit_m": extra_m,
        "total": len(original),
        "before": len(rows),
        "after": len(rows) - len(used),
        "alternatives": rows,
        "routes": used,
        "column_review": column_review(plan, report, verified),
    }


def protected(plan, report):
    return {key: divert(plan, report, key) for key in ["staff", "waste"]}
