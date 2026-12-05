from tools.topology_advice import suggest_topology
from domain.inputs import DesignError
from domain.topology_graph import require_current, zone_graph, zone_revision
from integrations.models import infer, infer_access, model_source, RELATION_WEIGHTS
from integrations.crew_events import crew_tool


def gcn(state, *, vocabulary, api, emit):
    emit("gcn", "running", tools=["access_gcn", "boundary_layout_gcn"])
    approved = state.get("topology")
    scores = approved["candidates"] if approved else None
    with crew_tool(emit, "gcn", "预测布局候选" if approved else "预测空间关系与布局候选") as tool:
        prediction = infer(state["boundary"], state["program"], vocabulary, access_scores=scores)
        tool["summary"] = f"读取 {len(prediction['access_scores'])} 条关系评分"
    advice = {"source": "not_requested", "preferred_pairs": [], "near_entrance": [], "rejected": []}
    if approved:
        advice = approved["advice"]
        prediction["models"].update(approved["model"])
    elif api:
        try:
            emit("gcn", "running", tools=["apiyi_layout_advice"])
            with crew_tool(emit, "gcn", "请求布局建议"):
                advice = suggest_topology(api, state["boundary"]["summary"], state["program"], prediction)
        except DesignError as exc:
            advice.update(source="failed", error=str(exc))
            emit("gcn", "degraded", reason=str(exc))
    allowed = {tuple(pair) for pair in state["program"]["optional_connections"]}
    allowed.difference_update(map(tuple, state["program"]["forbidden_connections"]))
    allowed.difference_update(map(tuple, state["program"]["required_connections"]))
    candidates = sorted((row for row in prediction["access_scores"] if tuple(row["pair"]) in allowed),
                        key=lambda row: row["score"], reverse=True)
    prediction["eligible_candidates"] = candidates
    emit("gcn", "completed", score_count=len(prediction["access_scores"]), candidates=candidates,
           analysis_note=f"从 {len(prediction['access_scores'])} 条关系评分中筛出了 {len(candidates)} 条可选关系，供后续布局比较。",
           advice_source=advice["source"])
    return {"prediction": prediction, "advice": advice}


def design_zone(request, boundary, program, vocabulary, api, emit):
    previous = request.get("previous")
    feedback = request.get("feedback")
    if feedback is not None and (not isinstance(feedback, str) or not feedback.strip() or len(feedback) > 2000):
        raise DesignError("请输入 1–2,000 字的拓扑修改意见。")
    if previous is not None:
        require_current(previous, "zone", zone_revision(boundary, program))
    if feedback and (previous is None or api is None):
        raise DesignError("拓扑修改需要当前图谱和可用的 AI 模型。")
    model = model_source("access_gcn", RELATION_WEIGHTS) if RELATION_WEIGHTS.is_file() else {}
    if previous and previous["model"] == model and model:
        candidates = previous["candidates"]
        emit("topology", "running", activity="继续使用本版边界与清单的 GCN 候选。")
    else:
        emit("topology", "running", tools=["access_gcn"])
        optional = set(map(tuple, program["optional_connections"]))
        optional.difference_update(map(tuple, program["required_connections"]))
        optional.difference_update(map(tuple, program["forbidden_connections"]))
        try:
            with crew_tool(emit, "topology", "预测空间关系") as tool:
                scores = infer_access(program["rooms"], vocabulary)
                tool["summary"] = f"读取 {len(scores)} 条关系评分"
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            scores, model = [], {}
            emit("topology", "degraded", reason=f"关系模型不可用，使用规则推理。{exc}")
        candidates = sorted((row for row in scores if tuple(row["pair"]) in optional),
                            key=lambda row: (-row["score"], row["pair"]))
    advice = {"source": "rules", "preferred_pairs": [], "near_entrance": [], "rejected": []}
    if api:
        emit("topology", "running", tools=["ai_topology_advice"])
        context = request.get("context") if isinstance(request.get("context"), dict) else {}
        try:
            with crew_tool(emit, "topology", "请求拓扑建议"):
                advice = suggest_topology(api, boundary["summary"], program, {"access_scores": candidates},
                                          feedback=feedback, previous=previous and previous["advice"], context=context)
        except DesignError as exc:
            if feedback:
                raise
            advice.update(source="failed", error=str(exc))
            emit("topology", "degraded", reason=str(exc))
    emit("topology", "running", tools=["validate_topology"],
         analysis_note=f"我会把 {len(candidates)} 条可选关系与必需及禁止的连接一起核对，再整理成图。")
    with crew_tool(emit, "topology", "校验并编制空间关系图"):
        return zone_graph(boundary, program, advice, candidates, model, previous)
