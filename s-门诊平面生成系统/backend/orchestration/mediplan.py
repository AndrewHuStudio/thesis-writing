"""MediPlan's backend entry point for a complete coordinated design turn."""

from dataclasses import dataclass
from time import perf_counter
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from agents.requirements.floor_requirements import process
from domain.inputs import DesignError
from domain.topology_coordination import TOPOLOGY_ACTIONS, topology_assignment
from integrations.ai import api_config
from integrations.resources import ROOT, read_vocabulary
from integrations.review_trace import graph_config
from orchestration.coordinator import coordinate_turn
from orchestration.generation_request import generation_input, generation_report
from orchestration.topology_design import TurnContext, design_graph
from orchestration.workflow import build_graph


class TurnInput(TypedDict):
    request: dict


class TurnOutput(TypedDict, total=False):
    status: str
    coordination: dict
    artifacts: dict
    receipt: dict
    steps: list[dict]


class TurnState(TurnInput, TurnOutput, total=False):
    project: dict
    route: str


ARTIFACTS = ("floor", "program", "analysis", "research", "case_report", "topology", "confirmed_topology", "report")
TOPOLOGY_STATUS = {
    "awaiting_input": "待补资料",
    "blocked": "硬约束冲突",
    "initial_assumption": "初始假设",
    "awaiting_review": "待确认拓扑",
}


def step(name, started, status, **fields):
    return dict(node=name, status=status, elapsed_ms=round((perf_counter() - started) * 1000), **fields)


@dataclass
class RhinoCoordination:
    api: object


def coordinate(state, runtime: Runtime[RhinoCoordination]):
    source = state.get("request")
    if not isinstance(source, dict) or not isinstance(source.get("allow_api", False), bool):
        raise DesignError("总图输入需要 request 对象，allow_api 须为布尔值。")
    rhino = isinstance(runtime.context, RhinoCoordination)
    source = dict(source) if rhino else dict(source, client_actions=True, topology_graphs=True, has_topology=bool(source.get("topology")))
    allow_api = True if rhino else source.pop("allow_api", False)
    publish = get_stream_writer()
    calls, steps = {}, []

    def observe(event):
        if event.get("stage") == "coordinator":
            action = event.get("action")
            phase = event.get("event")
            if phase == "call":
                calls[action] = perf_counter()
            elif phase in ("returned", "failed") and action in calls:
                steps.append(step(action, calls.pop(action), phase, summary=event.get("summary") or event.get("reason")))
        publish(event)

    started = perf_counter()
    config = runtime.context.api if rhino else (api_config(ROOT) if allow_api else None)
    reply, project = coordinate_turn(config, source, observe, local_only=not allow_api)
    steps.append(step("coordinate", started, reply["status"], action=reply["action"]))
    route = END
    status = reply["status"]
    action = reply["action"]
    graph = project.get("topology") or {}
    receipt = {}
    proof = reply.get("execution_authorization") or {}
    if action == "generate_plan" and graph.get("checksum") and proof.get("version") == graph["checksum"]:
        project["confirmed_topology"] = graph["checksum"]
    if status == "waiting" and not rhino:
        if action in TOPOLOGY_ACTIONS or (action == "generate_plan" and not graph):
            route = "topology"
        elif action == "generate_plan" and graph.get("checksum") and graph["checksum"] == project.get("confirmed_topology"):
            route = "generation"
        elif action == "generate_plan":
            status = "awaiting_confirmation"
            receipt = {"action": action, "status": status, "detail": "请先审阅并确认当前拓扑版本。"}
    return dict(coordination=reply, project=project, route=route, status=status, receipt=receipt,
                steps=steps, artifacts={key: project[key] for key in ARTIFACTS if project.get(key) is not None})


def topology_input(project, reply, packet=None):
    action = reply["action"]
    prior = project.get("topology") or {}
    prior = prior if prior.get("design_version") == "plan_topology.v1" else None
    task = reply.get("topology_task") or topology_assignment("start_topology", project.get("message"), None)
    request = dict(topology_task=task, previous=prior)
    if project.get("select"):
        request["select"] = project["select"]
    if action == "revise_topology" and prior:
        return request
    if packet:
        return request | dict(packet=packet)
    floor = project.get("floor")
    if floor:
        return request | dict(floor_draft=floor)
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
    return dict(status=status, steps=[*state["steps"], summary],
                receipt=dict(action=action, status=status, detail=detail),
                artifacts=state["artifacts"] | artifacts)


def start_step(state, stage):
    get_stream_writer()(dict(kind="stage", stage=stage, status="running", action=state["coordination"]["action"]))
    return perf_counter()


def build_mediplan():
    topology = design_graph()
    generation = build_graph(None, None, approved=True)

    def design_topology(state):
        started = start_step(state, "topology")
        project, reply = state["project"], state["coordination"]
        try:
            release = process({"action": "release", "draft": project.get("floor")}) if reply["action"] == "confirm_topology" else {}
            request = topology_input(project, reply, release.get("handoff"))
            allow_api = state["request"].get("allow_api") and request["topology_task"].get("focus")
            api = api_config(ROOT) if allow_api else None
            graph = topology.invoke({"request": request, "previous": request.get("previous")},
                                    context=TurnContext(api))["result"]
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
            prepared = generation_input(project, project["program"], read_vocabulary())
            report = generation_report(project, generation.invoke(prepared))
        except (ValueError, RuntimeError, OSError) as exc:
            return publish_receipt(state, "generation", started, "failed", str(exc))
        detail = "已返回通过质检的单区布局与审查结果。" if report["layout"] else "本次没有找到通过质检的布局。"
        return publish_receipt(state, "generation", started, report["status"], detail, report=report)

    graph = StateGraph(TurnState, input_schema=TurnInput, output_schema=TurnOutput)
    graph.add_node("coordinate", coordinate)
    graph.add_node("topology", design_topology)
    graph.add_node("generation", generate_plan)
    graph.add_edge(START, "coordinate")
    graph.add_conditional_edges("coordinate", lambda state: state["route"], ["topology", "generation", END])
    graph.add_edge("topology", END)
    graph.add_edge("generation", END)
    return graph.compile()


mediplan = build_mediplan()


def _stream_turn(source, emit, context=None):
    result = {}
    with tracing_context(enabled=False):
        for namespace, mode, value in mediplan.stream({"request": source}, graph_config(), context=context,
                                                      stream_mode=["custom", "updates"], subgraphs=True):
            if mode == "custom":
                emit(value)
            elif not namespace:
                for update in value.values():
                    result.update({key: field for key, field in update.items() if key in TurnOutput.__annotations__})
    return result


def execute_turn(source, allow_api, emit):
    return _stream_turn(source | {"allow_api": allow_api}, emit)


def execute_rhino_coordinate(source, api, emit):
    # The host applies receipts and starts geometry in its document after this node returns.
    return _stream_turn(source, emit, RhinoCoordination(api))["coordination"]
