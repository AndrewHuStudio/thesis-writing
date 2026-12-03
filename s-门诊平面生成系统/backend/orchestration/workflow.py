"""Coordinate the four stages and publish observable progress."""

from functools import partial
from uuid import uuid4
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from domain.inputs import DesignError
from domain.site_layout import footprint
from agents.requirements.program import task
from agents.topology import gcn
from agents.generation import generation
from agents.evaluation import evaluation
from integrations.resources import read_vocabulary
from integrations.review_trace import graph_config
from integrations.execution_events import ExecutionEvents
from orchestration.workflow_events import WORKER_TASKS, tracked_worker


class State(TypedDict, total=False):
    boundary: dict
    brief: str
    user_message: str
    program: dict
    prediction: dict
    advice: dict
    attempts: list
    layout: dict
    evaluation: dict
    compare_schemes: bool
    schemes: list
    topology: dict


def events(stage, status, **summary):
    get_stream_writer()({"kind": "stage", "stage": stage, "status": status, **summary})


def approval(state):
    if interrupt({"kind": "review_required", "room_count": len(state["program"]["rooms"])}) is not True:
        raise DesignError("A confirmed program is needed before running layout")
    return {}


def build_graph(vocabulary, api, *, approved=False, checkpointer=None, traced=False):
    def predict(state, *, emit):
        return gcn(state, vocabulary=vocabulary if vocabulary is not None else read_vocabulary(), api=api, emit=emit)

    builder = StateGraph(State)
    nodes = {"task": partial(task, vocabulary=vocabulary, api=api), "gcn": predict,
             "generation": generation, "evaluation": evaluation}
    for name, node in nodes.items():
        builder.add_node(name, tracked_worker(name, node) if traced and name in WORKER_TASKS else partial(node, emit=events))
    builder.add_edge(START, "task")
    if approved:
        builder.add_edge("task", "gcn")
    else:
        builder.add_node("approval", approval)
        builder.add_edge("task", "approval")
        builder.add_edge("approval", "gcn")
    builder.add_edge("gcn", "generation")
    builder.add_conditional_edges("generation", lambda state: "evaluation" if "layout" in state else END,
                                  ["evaluation", END])
    builder.add_edge("evaluation", END)
    return builder.compile(checkpointer=checkpointer)


def execute(state, vocabulary, api, *, confirmed, emit):
    traced = isinstance(emit, ExecutionEvents)
    graph = build_graph(vocabulary, api, checkpointer=InMemorySaver(), traced=traced)
    config = {**graph_config(), "configurable": {"thread_id": "local-run"}}

    # The graph runner owns these invocations. Attach each direction to the
    # existing stage event so older progress consumers keep their event order.
    invoked = {}

    def stream(command):
        for kind, payload in graph.stream(command, config, stream_mode=["custom", "updates"]):
            if kind == "custom":
                worker, status = payload["stage"], payload["status"]
                if not traced and worker in WORKER_TASKS:
                    route = None
                    if status == "running" and worker not in invoked:
                        invoked[worker] = uuid4().hex
                        route = ("plan_workflow", worker)
                    elif status in {"completed", "failed"} and worker in invoked:
                        route = (worker, "plan_workflow")
                    if route:
                        payload = {**payload, "handoff": {"id": invoked[worker], "from": route[0], "to": route[1]},
                                   "task_name": WORKER_TASKS[worker]}
                emit(payload)
            elif "__interrupt__" in payload:
                emit({"kind": "stage", "stage": "task", "status": "awaiting_confirmation"})

    with tracing_context(enabled=False):
        stream(state)
        if confirmed:
            stream(Command(resume=True))
    return graph.get_state(config).values



def result_from(state):
    frame = state["boundary"]

    def world(point):
        return [round(origin + horizontal * point[0] + vertical * point[1], 8)
                for origin, horizontal, vertical in zip(frame["origin"], frame["axis_x"], frame["axis_y"])]

    def line(points):
        return [world(point) for point in points]

    geometry = state.get("layout")
    result = {
        "schema_version": 1, "status": "completed" if geometry else "no_layout_found", "units": "metres",
        "boundary": frame, "program": state["program"], "prediction": state["prediction"], "advice": state["advice"],
        "attempts": state["attempts"], "layout": None, "evaluation": None,
    }
    if topology := state.get("topology"):
        result["topology"] = {key: topology[key] for key in ("schema_version", "revision", "checksum")}

    def to_world(geometry, review):
        layout = {"rooms": {room_id: line(ring) for room_id, ring in geometry["rooms"].items()},
                            "corridor": line(geometry["corridor"]), "centerline": line(geometry["centerline"]),
                            "entry": world(geometry["entry"]),
                            "doors": [door | {"line": line(door["line"])} for door in geometry["doors"]]}
        outline = footprint(geometry["rooms"], geometry["corridor"])
        for polygon in outline["polygons"]:
            polygon["exterior"] = line(polygon["exterior"])
            polygon["holes"] = [line(hole) for hole in polygon["holes"]]
        layout["footprint"] = outline
        evaluation = review | {name: review[name] | {"line": line(review[name]["line"])}
                                         for name in ("visibility", "patient_route", "staff_route")
                                         if "line" in review[name]}
        if "shared_lines" in review["flow_overlap"]:
            evaluation["flow_overlap"] = review["flow_overlap"] | {
                "shared_lines": [line(points) for points in review["flow_overlap"]["shared_lines"]]}
        sim = review.get("simulation", {})
        if sim.get("status") == "completed":
            evaluation["simulation"] = sim | {
                "tracks": [[step | {"from": world(step["from"]), "to": world(step["to"])} for step in track]
                           for track in sim["tracks"]],
                "hotspots": [spot | {"line": line(spot["line"])} for spot in sim["hotspots"]]}
        return {"layout": layout, "evaluation": evaluation}

    if geometry:
        if state.get("compare_schemes"):
            schemes = [to_world(item["layout"], item["evaluation"]) | {
                           "id": f"scheme-{i}", "status": "completed", "search": item["search"]}
                       for i, item in enumerate(state["schemes"], 1)]
            result.update(layout=schemes[0]["layout"], evaluation=schemes[0]["evaluation"], schemes=schemes)
        else:
            result.update(to_world(geometry, state["evaluation"]))
    return result
