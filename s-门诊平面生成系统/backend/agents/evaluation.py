from domain.patient_flow import simulate
from domain.review import evaluate
from integrations.crew_events import crew_tool


def evaluation(state, *, emit):
    tools = ["room_summary", "route_graph", "sight_line", "flow_overlap"]
    compare = state.get("compare_schemes", False)
    emit("evaluation", "running", tools=tools + (["patient_simulation"] if compare else []),
         analysis_note=f"我会对 {len(state['schemes'])} 个通过几何检查的方案逐一核对房间可达性与流线。")
    schemes = []
    for entry in state["schemes"]:
        with crew_tool(emit, "evaluation", "核对房间与流线") as tool:
            result = evaluate(state["program"], entry["layout"])
            tool["summary"] = f"已核对 {result['room_count']} 个房间"
        result["connection_checks"] = entry["audit"]["connection_checks"]
        if compare:
            with crew_tool(emit, "evaluation", "模拟患者流线"):
                result["simulation"] = simulate(state["program"], entry["layout"])
        schemes.append({"layout": entry["layout"], "evaluation": result, "search": entry["search"]})
    result = schemes[0]["evaluation"]
    emit("evaluation", "completed", scheme_count=len(schemes), room_count=result["room_count"],
           analysis_note=(f"已核对首选方案的 {result['room_count']} 个房间。"
                          f"本次可达性检查发现 {len(result['unreachable_rooms'])} 个不可达房间。"
                          "患者和员工流线的实际检查结果随方案回传。"),
           connection_checks=result["connection_checks"],
           unreachable_count=len(result["unreachable_rooms"]), routes={key: {
               field: result[key][field] for field in ("endpoints", "length_m", "status") if field in result[key]
           } for key in ("patient_route", "staff_route")}, unreachable=result["unreachable_rooms"])
    return {"evaluation": result, "schemes": schemes}
