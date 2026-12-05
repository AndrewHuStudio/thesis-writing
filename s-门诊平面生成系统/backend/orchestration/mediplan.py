"""MediPlan's backend entry point for a complete coordinated design turn."""

from time import perf_counter

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from agents.requirements.floor_requirements import process
from domain.topology_coordination import topology_assignment
from integrations.resources import read_vocabulary
from orchestration.coordinator_graph import (TurnInput, TurnOutput, TurnState, coordinate, execute_rhino_coordinate,
                                             step, stream_turn)
from orchestration.generation_request import generation_input, generation_report
from orchestration.topology_request import topology_request
from orchestration.workflow import build_graph


TOPOLOGY_STATUS = {
    "awaiting_input": "待补资料",
    "blocked": "硬约束冲突",
    "initial_assumption": "初始假设",
    "awaiting_review": "待确认拓扑",
}


def topology_input(project, reply, packet=None):
    action = reply["action"]
    prior = project.get("topology") or {}
    prior = prior if prior.get("design_version") == "plan_topology.v1" else None
    task = reply.get("topology_task") or topology_assignment("start_topology", project.get("message"), None)
    request = dict(topology_task=task, previous=prior)
    if not packet and not project.get("floor") and project.get("program_confirmed") and project.get("program"):
        request["generation_target"] = "single_zone"
    if action == "revise_topology" and prior:
        return request | ({"floor_draft": project["floor"]} if task.get("candidate_repair") and project.get("floor") else {})
    if packet:
        return request | dict(packet=packet)
    floor = project.get("floor")
    if floor:
        return request | dict(floor_draft=floor, research=project.get("research"))
    site = {key: project[key] for key in ("boundary", "entrance_edge", "entrance_point") if project.get(key) is not None}
    if project.get("building_setback"):
        site["setback"] = project["building_setback"]
    if project.get("boundary") and "building_footprint" in project:
        site["fixed_world"] = project["building_footprint"]
    if project.get("site_redline"):
        site["redline"] = project["site_redline"]
    if project.get("building_footprint") and "boundary" not in site:
        site["boundary"] = project["building_footprint"]
    research = project.get("research") or {}
    cases = [row for report in (project.get("case_report") or {}, research.get("cases") or {})
             for row in report.get("options", [])]
    cases = list({row.get("url") or row.get("name"): row for row in cases}.values())
    evidence = dict(site=site, cases=cases, standards=(research.get("standards") or {}).get("clauses", []))
    if project.get("program") or project.get("brief"):
        brief = project.get("program") or project["brief"]
        evidence["brief"] = {"text": brief} if isinstance(brief, str) else brief
    return request | dict(input=evidence | {"intent": task["original_request"] or task["request"]})


def publish_receipt(state, stage, started, status, detail, **artifacts):
    action = state["coordination"]["action"]
    summary = step(stage, started, status, action=action, summary=detail)
    get_stream_writer()(dict(kind="stage", stage=stage, status=status, action=action,
                             elapsed_ms=summary["elapsed_ms"], detail=detail))
    project = dict(state["project"], **artifacts)
    continuing = dict(project, allow_api=state["request"].get("allow_api", False),
                      design_result=dict(action=action, status=(
                          "未完成" if status in {"failed", "no_layout_found"} else
                          TOPOLOGY_STATUS.get(status, "已完成")), detail=detail))
    if stage == "topology" and artifacts.get("topology"):
        continuing["design_result"]["version"] = artifacts["topology"]["checksum"]
    if stage == "generation" and artifacts.get("report"):
        continuing["design_result"]["version"] = (project.get("topology") or {}).get("checksum")
        continuing["design_result"]["attempts"] = artifacts["report"].get("attempts", [])
    continuing.pop("concept_authorization", None)
    return dict(request=continuing, status=status, steps=[*state["steps"], summary],
                receipt=dict(action=action, status=status, detail=detail),
                artifacts=state["artifacts"] | artifacts)


def start_step(state, stage):
    get_stream_writer()(dict(kind="stage", stage=stage, status="running", action=state["coordination"]["action"]))
    return perf_counter()


def build_mediplan():
    generation = build_graph(None, None, approved=True)

    def design_topology(state):
        started = start_step(state, "topology")
        project, reply = state["project"], state["coordination"]
        try:
            release = process({"action": "release", "draft": project.get("floor")}) if reply["action"] == "confirm_topology" else {}
            request = topology_input(project, reply, release.get("handoff"))
            allow_api = state["request"].get("allow_api") and request["topology_task"].get("focus")
            graph = topology_request(request, bool(allow_api), get_stream_writer())
        except (ValueError, RuntimeError, OSError) as exc:
            return publish_receipt(state, "topology", started, "failed", str(exc))
        status = graph["status"]
        detail = TOPOLOGY_STATUS.get(status, "已返回空间图谱")
        if graph.get("handoff_reason"):
            detail += f"。{graph['handoff_reason']}"
        if reply["action"] == "generate_plan" and graph.get("handoff"):
            status, detail = "awaiting_confirmation", "已生成空间图谱，请先审阅并确认当前版本。"
        return publish_receipt(state, "topology", started, status, detail,
                               topology=graph, confirmed_topology=None, report=None,
                               **({"floor": release["draft"]} if release else {}))

    def generate_plan(state):
        started = start_step(state, "generation")
        project = state["project"]
        try:
            if project.get("concept_authorization"):
                from orchestration.concept_generation import generate_concept
                report = generate_concept(project, read_vocabulary(), get_stream_writer())
            else:
                prepared = generation_input(project, project["program"], read_vocabulary())
                report = generation_report(project, generation.invoke(prepared))
        except (ValueError, RuntimeError, OSError) as exc:
            return publish_receipt(state, "generation", started, "failed", str(exc))
        detail = "已返回通过质检的布局与审查结果。" if report["layout"] else "本次没有找到通过质检的布局。"
        return publish_receipt(state, "generation", started, report["status"], detail, report=report)

    graph = StateGraph(TurnState, input_schema=TurnInput, output_schema=TurnOutput)
    graph.add_node("coordinate", coordinate)
    graph.add_node("topology", design_topology)
    graph.add_node("generation", generate_plan)
    graph.add_edge(START, "coordinate")
    graph.add_conditional_edges("coordinate", lambda state: state["route"], ["topology", "generation", END])
    graph.add_edge("topology", "coordinate")
    graph.add_edge("generation", "coordinate")
    return graph.compile()


mediplan = build_mediplan()


def execute_turn(source, allow_api, emit):
    return stream_turn(mediplan, source | {"allow_api": allow_api}, emit)
