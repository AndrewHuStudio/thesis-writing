"""Validate performance accounting and application-layer optimisations."""

from experiments.performance_metrics import overlap_seconds, actions


def test_parallel_time_and_nested_delegation():
    assert overlap_seconds([(5, 7), (0, 6), (1, 2), (10, 11)]) == 8
    events = [
        dict(kind="model_finished", task_id="a", agent="lead", usage={}),
        dict(kind="model_finished", task_id="b", agent="layout", usage={}),
        dict(kind="tool_result", task_id="b", receipt=dict(tool="read_artifact", ok=True)),
        dict(kind="tool_result", task_id="a", receipt=dict(tool="delegate", ok=True)),
    ]
    rows = actions(events)
    assert [r["tools"] for r in rows] == [["delegate"], ["read_artifact"]]
