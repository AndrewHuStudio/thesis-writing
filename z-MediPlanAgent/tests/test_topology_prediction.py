"""Regression checks for the prediction tool's versioned design inputs."""

from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator

from core.store import Store
from core.tools import ToolError
from experiments.topology03a import input_brief
import test_spatial_topology as topology_tests
from test_requirements import example_brief
from test_runtime import call, finish, reply
from tools.design_brief import BRIEF_KEY
from tools.space_instances import expand_instances
from tools.spatial_topology import TOPOLOGY_KEY
from tools.topology_gcn import DEFAULT_MODEL, PREDICTION_SCHEMA, TOOL_NAME, predict_access, prediction_receipt
from tools.topology_prediction_inputs import brief_prediction_inputs


def test_initial_predictions_are_versioned_advisory_and_share_the_instance_allocator(tmp_path):
    store = Store(tmp_path / "project.sqlite3")
    brief = input_brief()
    store.seed({BRIEF_KEY: brief})
    eligible = {"from_id": "brief:wait:1", "to_id": "brief:exam:1", "relation": "access", "logit": 0.2}
    forbidden = {"from_id": "brief:entry:1", "to_id": "brief:exam:2", "relation": "access", "logit": 0.9}

    default = []

    def score(projected, *, model=DEFAULT_MODEL):
        default.append(model)
        assert projected["instances"] == expand_instances(projected["nodes"], {})["instances"]
        assert len(projected["instances"]) == 6
        return {"model": model, "budget": 2, "candidates": [forbidden, eligible]}

    with patch("tools.topology_gcn.score_instances", side_effect=score):
        receipt = prediction_receipt({"brief_revision": 1}, store)
        same = predict_access({"brief_revision": 1, "model": "MLP"}, store)
    assert default == ["Frequency", "MLP"]
    assert receipt["input_sha256"] == same["input_sha256"]
    assert receipt["raw_candidates"] == [forbidden, eligible]
    assert receipt["blocked_candidates"] == [forbidden | {"blocked_by": "confirmed_brief_separation"}]
    assert same["candidates"] == [eligible] and same["candidate_count"] == 1
    assert store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY] == (0, None)


def test_projection_preserves_unknown_counts_and_refuses_unbound_semantics():
    brief = example_brief()
    allocation = brief_prediction_inputs(brief, [])
    assert all(row["room_id"] == "exam" for row in allocation["instances"])
    assert {row["id"] for row in allocation["nodes"] if row["quantity"] is None} == {"wait"}
    assert allocation["instances"][0]["semantics"]["type"] == "unknown"
    with pytest.raises(ToolError, match="formal room ID"):
        brief_prediction_inputs(brief, [{"room_id": "invented", "semantics": {}}])


def test_prediction_rejects_old_versions_and_revision_changes_during_inference(tmp_path):
    schema = Draft202012Validator(PREDICTION_SCHEMA)
    assert not schema.is_valid({"brief_revision": 1, "revision": 1})
    assert not schema.is_valid({"revision": 1, "room_semantics": []})
    store = Store(tmp_path / "project.sqlite3")
    brief = input_brief()
    store.seed({BRIEF_KEY: brief})
    with pytest.raises(ToolError, match="current formal design_brief revision"):
        predict_access({"brief_revision": 2, "model": "GCN"}, store)

    def changed(_):
        store.commit("new brief", key=BRIEF_KEY, expected_revision=1, value=brief | {"summary": "新的任务书"})
        return {"candidates": []}

    with patch("tools.topology_gcn.score_instances", side_effect=changed), pytest.raises(ToolError, match="during inference"):
        predict_access({"brief_revision": 1}, store)


def test_normal_design_graph_can_call_prediction_before_publishing():
    test = topology_tests.TopologyTests()
    test.setUp()
    try:
        test.store.seed({BRIEF_KEY: test.brief})
        with patch("tools.topology_gcn.score_instances", return_value={"candidates": []}) as score:
            state, events = test.run_graph([topology_tests.delegate("design"),
                                           reply(call(TOOL_NAME, {"brief_revision": 1})),
                                           topology_tests.publication(0, 1, topology_tests.example_topology()),
                                           finish(), finish()],
                                          "topology", {"operation": "design"})
        assert state["status"] == "completed"
        scored = score.call_args.args[0]
        published = test.store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][1]
        assert {row["id"] for row in scored["instances"]} <= {row["id"] for row in published["instances"]}
        receipt, = [row["receipt"] for row in events if row.get("receipt", {}).get("tool") == TOOL_NAME]
        assert receipt["ok"] and receipt["data"]["unresolved_node_ids"] == ["wait"]
    finally:
        test.doCleanups()
