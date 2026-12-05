"""The shared coordination node and thin Rhino graph. The host owns geometry execution."""

from dataclasses import dataclass
from functools import lru_cache
from time import perf_counter
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from domain.inputs import DesignError
from domain.topology_coordination import TOPOLOGY_ACTIONS
from integrations.ai import api_config
from integrations.resources import ROOT
from integrations.review_trace import graph_config
from orchestration.coordinator import coordinate_turn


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


ARTIFACTS = ("task_state", "brief_source", "floor", "program", "analysis", "research", "case_report", "topology", "confirmed_topology", "report")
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
    calls, steps = {}, list(state.get("steps") or [])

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
    if rhino:
        return dict(coordination=reply)
    steps.append(step("coordinate", started, reply["status"], action=reply["action"]))
    route = END
    status = reply["status"]
    action = reply["action"]
    graph = project.get("topology") or {}
    receipt = state.get("receipt") or {}
    proof = reply.get("execution_authorization") or {}
    if action == "generate_plan" and graph.get("checksum") and proof.get("version") == graph["checksum"]:
        project["confirmed_topology"] = graph["checksum"]
    if status == "waiting":
        if action == "generate_concept" and proof.get("version") == graph.get("checksum"):
            project["concept_authorization"] = proof
            route = "generation"
        elif action in TOPOLOGY_ACTIONS or (action == "generate_plan" and not graph):
            route = "topology"
        elif action == "generate_plan" and graph.get("checksum") and graph["checksum"] == project.get("confirmed_topology"):
            route = "generation"
        elif action == "generate_plan":
            status = "awaiting_confirmation"
            receipt = {"action": action, "status": status, "detail": "请先审阅并确认当前拓扑版本。"}
    return dict(coordination=reply, project=project, route=route, status=status, receipt=receipt,
                steps=steps, artifacts={key: project[key] for key in ARTIFACTS if project.get(key) is not None})


def stream_turn(graph, source, emit, context=None):
    result = {}
    with tracing_context(enabled=False):
        for namespace, mode, value in graph.stream({"request": source}, graph_config(), context=context,
                                                      stream_mode=["custom", "updates"], subgraphs=True):
            if mode == "custom":
                emit(value)
            elif not namespace:
                for update in value.values():
                    result.update({key: field for key, field in update.items() if key in TurnOutput.__annotations__})
    return result


@lru_cache(maxsize=1)
def rhino_graph():
    graph = StateGraph(TurnState, input_schema=TurnInput, output_schema=TurnOutput)
    graph.add_node("coordinate", coordinate)
    graph.add_edge(START, "coordinate")
    graph.add_edge("coordinate", END)
    return graph.compile()


def execute_rhino_coordinate(source, api, emit):
    return stream_turn(rhino_graph(), source, emit, RhinoCoordination(api))["coordination"]
