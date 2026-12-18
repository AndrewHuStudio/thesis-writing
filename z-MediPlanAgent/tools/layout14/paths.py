"""Second pass with reserved pillar clearance. The frozen point-path audit remains comparable to Layout12."""

import shapely as sh

from tools.layout10.review import site_audit
from tools.layout12.review_routes import entries, tours

from .check import traces


def clearance_paths(plan, report):
    if not report.get("ok") or not plan["grid"]["columns"]:
        raise ValueError("Expected a reviewed frame")
    rooms = {r["id"]: r for r in plan["rooms"]}
    keys = [r["id"] for r in plan["grid"]["columns"]]
    columns = [sh.box(*r["box"]) for r in plan["grid"]["columns"]]
    tree = sh.STRtree(columns)
    reserves = []
    for k, row in rooms.items():
        for idx in sorted(tree.query(sh.box(*row["clear"]), predicate="dwithin", distance=0.65)):
            x, y, u, v = columns[idx].bounds
            # Aisles adds a 10 mm obstruction margin. Leave a further millimetre for tolerances.
            reserves.append({"room_id": k, "box": [x - 0.441, y - 0.441, u + 0.441, v + 0.441]})
    errors = []
    mass = sh.union_all([sh.box(*r["box"]) for r in rooms.values()])
    _, exterior = site_audit(plan["project"], mass, plan["outset"], errors)
    shadow = sh.union_all([c.buffer(0.451, join_style="mitre") for c in columns])
    arrivals = entries(plan["project"], rooms, plan["doors"], exterior - shadow, plan["outset"], errors)
    if errors:
        return {"ok": False, "issues": errors}
    metrics, paths = tours(
        plan["project"], rooms, plan["doors"], plan["furniture"] + reserves, arrivals, errors
    )
    if not errors:
        for role, previous in report["routes"].items():
            if sorted(t["target"] for t in previous) != sorted(t["target"] for t in paths[role]):
                errors.append("missing_target:" + role)
    result = {"ok": False, "issues": errors, "metrics": metrics, "routes": paths}
    if errors:
        return result
    result["entries"] = arrivals
    result["check"] = traces(report | {"routes": paths, "entries": arrivals}, keys, columns, tree, errors)
    traces_all = [
        sh.LineString(t["points"]) for k, rows in paths.items() if k not in ("clean", "waste") for t in rows
    ]
    traces_all.extend(sh.LineString(e["approach"]) for e in arrivals.values())
    result["sweeps"] = len(traces_all)
    square = shadow.buffer(-0.001001, join_style="mitre")
    sh.prepare(square)
    result["square_post_hits"] = sum(square.intersects(t) for t in traces_all)
    if result["square_post_hits"]:
        errors.append("pillar setback missed")
    near = []
    for role, journeys in paths.items():
        if role in ("waste", "clean"):
            continue
        for path in journeys:
            line = sh.LineString(path["points"])
            j = tree.nearest(line)
            d = columns[j].distance(line)
            if d < 0.45 - 1e-6:
                near.append({"role": role, "room": path["target"], "post": keys[j], "distance": round(d, 5)})
    result["indoor_near"] = near
    result["ok"] = not errors
    return result
