from tools.topology_advice import suggest_topology
from domain.inputs import DesignError
from integrations.models import infer


def gcn(state, *, vocabulary, api, emit):
    emit("gcn", "running", tools=["access_gcn", "boundary_layout_gcn"])
    prediction = infer(state["boundary"], state["program"], vocabulary)
    advice = {"source": "not_requested", "preferred_pairs": [], "near_entrance": [], "rejected": []}
    if api:
        try:
            emit("gcn", "running", tools=["apiyi_layout_advice"])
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
           advice_source=advice["source"])
    return {"prediction": prediction, "advice": advice}
