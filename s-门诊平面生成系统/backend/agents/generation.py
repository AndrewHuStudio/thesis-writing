from math import isclose

from shapely.geometry import Polygon

from domain.inputs import DesignError
from domain.layout import PlacementFailure, generate_layout
from domain.review import audit
from integrations.crew_events import crew_tool
from integrations.models import infer
from integrations.resources import read_vocabulary


def candidate_searches(state, modes):
    original = state["prediction"]
    selection = original.get("candidate_selection") or {}
    selected = selection.get("selected_candidate")
    indices = [selected] + [i for i in range(selection.get("candidates", 1)) if selected is not None and i != selected]
    for index in indices:
        prediction = original
        if index != selected:
            prediction = infer(state["boundary"], state["program"], read_vocabulary(),
                               access_scores=original["access_scores"],
                               candidate_seed=selection["seed"] + index, candidate_count=1)
            score = prediction["candidate_selection"]["constraint_scores"][0]
            if (prediction["models"]["boundary_layout_gcn"] != original["models"]["boundary_layout_gcn"]
                    or not isclose(score, selection["constraint_scores"][index], rel_tol=1e-5, abs_tol=1e-7)):
                raise DesignError("原初排候选的权重或评分已改变，请重新运行初排。")
        for mode in modes:
            yield index, prediction, mode


def generation(state, *, emit):
    attempts = []
    accepted = []
    compare = state.get("compare_schemes", False)
    modes = (0, 2, 1, 3) if compare else (0, 1)
    selection = state["prediction"].get("candidate_selection") or {}
    limit = len(modes) * selection.get("candidates", 1)
    for number, (index, prediction, attempt) in enumerate(candidate_searches(state, modes), 1):
        emit("generation", "running", attempt=number, tools=["corridor_search", "room_placement"])
        try:
            with crew_tool(emit, "generation", "生成房间布局") as tool:
                layout = generate_layout(state["boundary"], state["program"], prediction, state["advice"], attempt)
                tool["summary"] = f"第 {number} 次布局 · {len(layout['rooms'])} 个房间"
            emit("generation", "running", attempt=number, tools=["geometry_audit"])
            with crew_tool(emit, "generation", "几何校验") as tool:
                result = audit(state["boundary"], state["program"], layout)
                tool["summary"] = "通过几何检查" if result["passed"] else f"发现 {len(result['issues'])} 项问题"
        except DesignError as exc:
            layout = None
            result = {"passed": False, "issues": [{"code": "search_failed", "detail": str(exc)}]}
            if isinstance(exc, PlacementFailure):
                result["diagnosis"] = exc.diagnosis
        search = {"attempt": number}
        if index is not None:
            search["candidate_index"] = index
        if compare:
            search.update(corridor_search=attempt % 2, placement_target="mirrored" if attempt >= 2 else "model")
        attempts.append(result | search)
        if result["passed"]:
            if not accepted or distinct_layout(accepted[0]["layout"], layout):
                accepted.append({"layout": layout, "audit": result, "search": search})
                emit("generation", "running", attempt=number,
                       activity=f"第 {number} 次布局通过几何检查，已保留为方案 {len(accepted)}。",
                       analysis_note=f"这一轮为 {len(layout['rooms'])} 个房间找到了一组通过几何检查的落位。"
                                     f"我把它保留为方案 {len(accepted)}，交给 Reviewer 核对房间和流线。")
            else:
                emit("generation", "running", attempt=number,
                       activity=f"第 {number} 次布局通过几何检查，与已有方案相似，未另存方案。")
            if not compare or len(accepted) == 2:
                break
        elif not accepted:
            action = "我会试另一组布局。" if number < limit else "本轮仍缺少通过检查的布局。"
            emit("generation", "retrying" if number < limit else "failed", issues=result["issues"],
                 analysis_note=f"第 {number} 次布局有 {len(result['issues'])} 项未通过检查。{action}")
        else:
            emit("generation", "running", attempt=number, issues=result["issues"],
                   activity=f"第 {number} 次布局未通过几何检查，保留先前通过的方案。")
        if attempt == modes[-1] and accepted:
            break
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
