from domain.patient_flow import simulate
from domain.review import evaluate


def evaluation(state, *, emit):
    tools = ["room_summary", "route_graph", "sight_line", "flow_overlap"]
    compare = state.get("compare_schemes", False)
    emit("evaluation", "running", tools=tools + (["patient_simulation"] if compare else []))
    schemes = []
    for entry in state["schemes"]:
        result = evaluate(state["program"], entry["layout"])
        result["connection_checks"] = entry["audit"]["connection_checks"]
        if compare:
            result["simulation"] = simulate(state["program"], entry["layout"])
        schemes.append({"layout": entry["layout"], "evaluation": result, "search": entry["search"]})
    result = schemes[0]["evaluation"]
    emit("evaluation", "completed", scheme_count=len(schemes), room_count=result["room_count"],
           connection_checks=result["connection_checks"],
           unreachable_count=len(result["unreachable_rooms"]), routes={key: {
               field: result[key][field] for field in ("endpoints", "length_m", "status") if field in result[key]
           } for key in ("patient_route", "staff_route")}, unreachable=result["unreachable_rooms"])
    return {"evaluation": result, "schemes": schemes}
