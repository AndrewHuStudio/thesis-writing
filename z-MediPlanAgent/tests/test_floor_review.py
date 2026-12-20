"""Formal graph and real measured layouts. Only the model replies are scripted."""

from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from shapely import LineString

from mediplan import graph_config, mediplan
from test_layout_delivery import INPUT, network, publish
from test_runtime import ScriptedModel, call, finish, reply
from tools.layout_contract import FLOOR_LAYOUT
from tools.layout_tools import GENERATE, PUBLISH, REPAIR, STUDY


@pytest.fixture
def delivered(network):
    publish(network, GENERATE, STUDY, INPUT)
    publish(network, REPAIR, STUDY, dict(expected_revision=1, candidate=1, decision="fit furniture"))
    publish(network, PUBLISH, FLOOR_LAYOUT, dict(expected_revision=0, study_revision=2,
                                                 candidate=2, decision="verified"))
    return network


def test_lead_receives_versioned_door_to_room_routes(delivered):
    scope = {"floor_revision": 1}
    job = dict(agent="reviewer", assignment="复核各诊室通行", task_scope=scope)
    model = ScriptedModel(reply(call("delegate", job)),
                          reply(call("review_floor_layout", scope | {"expected_revision": 0})),
                          finish(), finish())
    graph = mediplan(model, delivered, checkpointer=InMemorySaver())
    state = graph.invoke(dict(goal="审查平面", task_type="floor_review", task_scope=scope),
                         graph_config(str(uuid4())))
    assert state["status"] == "completed"
    assert "review_floor_layout" not in model.requests[0][1]
    assert "publish_floor_layout" not in model.requests[1][1]
    assert state["completion_result"]["artifact"] == {"key": "floor_review_report", "revision": 1}
    revision, report, stale = delivered.describe(["floor_review_report"])["floor_review_report"]
    assert revision == 1 and not stale
    assert report["sources"]["floor_layout"] == 1
    assert report["indoor"]["patient"]["count"] == 3
    assert report["not_evaluated"]["staff"]
    floor = delivered.read(["floor_layout"])["floor_layout"][1]
    door = next(d for d in floor["openings"] if d["to_id"] is None)
    for route in report["routes"]:
        assert route["doorIds"][0] == door["id"]
        assert route["points"][0] == list(LineString(door["segment"]).centroid.coords[0])
        assert route["indoorM"] == pytest.approx(LineString(route["points"]).length)
        assert route["totalM"] > route["indoorM"]
    assert {r["target"] for r in report["routes"]} == {f"brief:exam:{i}" for i in (1, 2, 3)}
    delivered.commit("change", key="project", expected_revision=1, value={})
    assert delivered.describe(["floor_review_report"])["floor_review_report"][2]


def test_reassessment_detects_removed_destinations_and_unchanged_geometry(delivered):
    from tools.reviewer.publication import REPORT, REPORT_KEY, REVIEW_FLOOR
    from tools.reviewer.recheck import comparison
    from copy import deepcopy

    publish(delivered, REVIEW_FLOOR, REPORT, dict(expected_revision=0, floor_revision=1))
    before = delivered.read([REPORT_KEY])[REPORT_KEY][1]
    after = deepcopy(before)
    after["sources"]["floor_layout"] = 2
    assert comparison(before, after)["status"] == "unchanged"
    after["planId"] = "new"
    after["routes"].pop()
    assert comparison(before, after)["status"] == "not_comparable"
    after["routes"] = before["routes"]
    after["rooms"].pop()
    assert comparison(before, after)["status"] == "not_comparable"


def test_stale_or_forged_review_cannot_be_delivered(delivered):
    from core.artifacts import validate_value
    from core.tools import ToolError
    from tools.reviewer.publication import REPORT, REPORT_KEY, REVIEW_FLOOR

    with pytest.raises(ToolError, match="current floor_layout"):
        publish(delivered, REVIEW_FLOOR, REPORT, dict(expected_revision=0, floor_revision=2))
    publish(delivered, REVIEW_FLOOR, REPORT, dict(expected_revision=0, floor_revision=1))
    report = delivered.read([REPORT_KEY])[REPORT_KEY][1]
    report["routes"][0]["indoorM"] = 0
    with pytest.raises(ToolError, match="differs"):
        validate_value(REPORT_KEY, REPORT, report, delivered.read)


@pytest.mark.parametrize("stop", ["limit_reached", "needs_input"])
def test_published_report_requires_handoff_and_resolves_without_duplicate(delivered, stop):
    scope = {"floor_revision": 1}
    job = dict(agent="reviewer", assignment="独立复核", task_scope=scope)

    def continue_assignment(_):
        from core.model import decode
        messages = model.requests[-1][0]
        receipt = next(decode(row["content"]) for row in reversed(messages)
                       if row["role"] == "tool" and decode(row["content"])["tool"] == "delegate")
        assert receipt["data"]["status"] == stop
        return reply(call("delegate", dict(agent="reviewer", assignment="核实已发布报告，交代未解决项",
                                           resume_from=receipt["data"]["task_id"])))

    pause = [finish(stop)] if stop == "needs_input" else []
    model = ScriptedModel(reply(call("delegate", job)),
                          reply(call("review_floor_layout", scope | {"expected_revision": 0})),
                          *pause, finish(), continue_assignment, finish(), finish())
    graph = mediplan(model, delivered, checkpointer=InMemorySaver(),
                     agent_step_budgets={"reviewer": 1 + len(pause)})
    state = graph.invoke(dict(goal="审查平面", task_type="floor_review", task_scope=scope),
                         graph_config(uuid4().hex))
    assert state["status"] == "completed"
    first, second = state["continuations"]
    handoffs = state["completion_result"]["handoffs"]
    assert not handoffs["unresolved"]
    resolved, = handoffs["resolved"]
    assert resolved["task_id"] == first and resolved["status"] == stop
    assert resolved["resolved_by"] == dict(task_id=second, artifact=dict(key="floor_review_report", revision=1))
    assert delivered.describe(["floor_review_report"])["floor_review_report"][0] == 1
