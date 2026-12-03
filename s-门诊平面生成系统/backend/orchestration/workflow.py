"""Coordinate the four stages and publish observable progress."""

from functools import partial
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from domain.inputs import DesignError
from agents.requirements.program import task
from agents.topology import gcn
from agents.generation import generation
from agents.evaluation import evaluation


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


def build_graph(vocabulary, api):
    builder = StateGraph(State)
    nodes = {"task": partial(task, vocabulary=vocabulary, api=api, emit=events), "approval": approval,
             "gcn": partial(gcn, vocabulary=vocabulary, api=api, emit=events),
             "generation": partial(generation, emit=events), "evaluation": partial(evaluation, emit=events)}
    for name, node in nodes.items():
        builder.add_node(name, node)
    builder.add_edge(START, "task")
    builder.add_edge("task", "approval")
    builder.add_edge("approval", "gcn")
    builder.add_edge("gcn", "generation")
    builder.add_conditional_edges("generation", lambda state: "evaluation" if "layout" in state else END,
                                  ["evaluation", END])
    builder.add_edge("evaluation", END)
    return builder.compile(checkpointer=InMemorySaver())


def execute(state, vocabulary, api, *, confirmed, emit):
    graph = build_graph(vocabulary, api)
    config = {"configurable": {"thread_id": "local-run"}}

    def stream(command):
        for kind, payload in graph.stream(command, config, stream_mode=["custom", "updates"]):
            if kind == "custom":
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
