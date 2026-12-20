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


def test_storage_roundtrip_and_legacy_reads():
    import pytest
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
    from checkpoint_storage import PackedCheckpoints

    original = JsonPlusSerializer()
    codec = PackedCheckpoints(original)
    payload = {"evidence": [{"id": i, "result": "rooms" * 150} for i in range(30)]}
    raw = original.dumps_typed(payload)
    packed = codec.dumps_typed(payload)
    assert len(packed[1]) < len(raw[1]) // 5
    assert codec.loads_typed(raw) == codec.loads_typed(packed) == payload
    assert codec.dumps_typed({"x": 1}) == original.dumps_typed({"x": 1})
    for corrupt in (packed[1][:-4], packed[1]+b"abc", bytes(5)):
        with pytest.raises(ValueError):
            codec.loads_typed((packed[0], corrupt))


def test_reopen_pause_and_resume_after_compression(tmp_path):
    from uuid import uuid4
    from langgraph.checkpoint.sqlite import SqliteSaver
    from core.store import Store
    from mediplan import continue_graph, graph_config, mediplan
    from checkpoint_storage import PackedCheckpoints
    from test_runtime import ScriptedModel, call, finish, reply
    path = tmp_path / "checkpoint.sqlite3"
    store = Store(path)
    store.seed({"project": {"letter": "约束" * 1000}})
    model = ScriptedModel(reply(call("read_state", {"keys": ["project"]})), finish())
    cfg = graph_config(str(uuid4()))
    with SqliteSaver.from_conn_string(str(path)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        graph = mediplan(model, store, checkpointer=saver)
        graph.invoke(dict(goal="只读项目，保留以下条件。" + "保留诊室及药房。" * 160, task_type="read_state", task_scope={"keys": ["project"]},
                          task_budget=1), cfg)
        state = graph.get_state(cfg)
        assert state.values["stop_reason"] == "task_budget"
        assert saver.conn.execute("select count(*) from checkpoints where type != 'msgpack'").fetchone()[0]
    with SqliteSaver.from_conn_string(str(path)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        graph = mediplan(model, store, checkpointer=saver)
        _, command = continue_graph(graph.get_state(cfg), None, additional_steps=1)
        result = graph.invoke(command, cfg)
        assert result["status"] == "completed"
        assert result["evidence"][0]["receipt"]["data"]["project"]["revision"] == 1
        assert len(list(graph.get_state_history(cfg))) > 3


def test_path_reuse_excludes_changed_obstacles_and_endpoints():
    from shapely import box
    from tools.layout_geometry.routes import visible_path, _visible_path

    _visible_path.cache_clear()
    surface = box(0, 0, 9, 9)
    a, b = (1, 4), (8, 4)
    path = visible_path(surface, a, b)
    path.clear()
    assert visible_path(box(0, 0, 9, 9), a, b) == [a, b]
    assert _visible_path.cache_info().hits == 1
    assert visible_path(surface-box(4, 0, 5, 9), a, b) is None
    assert len(visible_path(surface-box(4, 1, 5, 7), a, b)) == 4
    assert visible_path(surface, a, (12, 4)) is None
    assert _visible_path.cache_info().misses == 4


def test_reassessment_revalidates_dependencies_and_protects_results(monkeypatch):
    from tools.layout17 import agents
    from tools.layout18.formal import assess
    from core.tools import ToolError
    import pytest

    calls = []

    def measure(brief, case, floor, org):
        calls.append((brief, case, floor, org))
        return [], {"hospital": {"ok": bool(floor["doors"])}}, []

    monkeypatch.setattr(agents, "reassess", measure)
    floor = dict(case={"x": 1}, plan=dict(doors=[1]), organization={}, sources={"design_brief": 7})
    result = assess({}, floor)
    result["hospital"]["ok"] = False
    assert assess({}, floor)["hospital"]["ok"] and len(calls) == 1
    assess({}, floor, phase=("review", 1))
    assess({}, floor, phase=("review", 2))
    assess({"area": 4}, floor)
    assess({}, floor | {"sources": {"design_brief": 8}})
    assess({}, floor | {"organization": {"entrance": 2}})
    assert len(calls) == 6
    for _ in range(2):
        with pytest.raises(ToolError):
            assess({}, floor | {"plan": {"doors": []}})
    assert len(calls) == 8
