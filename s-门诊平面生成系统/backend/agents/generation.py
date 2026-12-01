from shapely.geometry import Polygon

from domain.inputs import DesignError
from domain.layout import generate_layout
from domain.review import audit


def generation(state, *, emit):
    attempts = []
    accepted = []
    compare = state.get("compare_schemes", False)
    for number, attempt in enumerate((0, 2, 1, 3) if compare else (0, 1), 1):
        emit("generation", "running", attempt=number, tools=["corridor_search", "room_placement"])
        try:
            layout = generate_layout(state["boundary"], state["program"], state["prediction"], state["advice"], attempt)
            emit("generation", "running", attempt=number, tools=["geometry_audit"])
            result = audit(state["boundary"], state["program"], layout)
        except DesignError as exc:
            layout = None
            result = {"passed": False, "issues": [{"code": "search_failed", "detail": str(exc)}]}
        search = {"attempt": number}
        if compare:
            search.update(corridor_search=attempt % 2, placement_target="mirrored" if attempt >= 2 else "model")
        attempts.append(result | search)
        if result["passed"]:
            if not accepted or distinct_layout(accepted[0]["layout"], layout):
                accepted.append({"layout": layout, "audit": result, "search": search})
                emit("generation", "running", attempt=number,
                       activity=f"第 {number} 次布局通过几何检查，已保留为方案 {len(accepted)}。")
            else:
                emit("generation", "running", attempt=number,
                       activity=f"第 {number} 次布局通过几何检查，与已有方案相似，未另存方案。")
            if not compare or len(accepted) == 2:
                break
        elif not accepted:
            emit("generation", "retrying" if number < (4 if compare else 2) else "failed", issues=result["issues"])
        else:
            emit("generation", "running", attempt=number, issues=result["issues"],
                   activity=f"第 {number} 次布局未通过几何检查，保留先前通过的方案。")
    if accepted:
        first = accepted[0]
        emit("generation", "completed", scheme_count=len(accepted), room_count=len(first["layout"]["rooms"]),
               doors=first["audit"]["realized_connections"])
        return {"layout": first["layout"], "attempts": attempts, "schemes": accepted}
    return {"attempts": attempts}


def distinct_layout(first, second):
    if not Polygon(first["corridor"]).equals(Polygon(second["corridor"])):
        return True
    return any(Polygon(ring).centroid.distance(Polygon(first["rooms"][rid]).centroid) >= 1
               for rid, ring in second["rooms"].items())
