"""Exercise transport failures and session boundaries without any live provider or user project."""

import io
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from core.budget import TaskBudget
from core.model import ApiyiModel
from core.store import Store
from mediplan import continue_graph, graph_config, mediplan
from test_runtime import reply, call
from test_runtime import ScriptedModel, finish


class Stream(io.BytesIO):
    headers = SimpleNamespace(get_content_type=lambda: "text/event-stream")


def offline(kind):
    def send(*args, **kwargs):
        if kind == "timeout":
            raise TimeoutError
        if kind == "partial":
            return Stream(b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n')
        if kind == "interrupted":
            return Stream(b'data: {"error":{}}\n\n')
        if kind == "malformed":
            return Stream(b'data: !\n\n')
        raise HTTPError("https://example.invalid", int(kind), "injected", {}, None)
    return send


def invoke(db, config, model, payload):
    with SqliteSaver.from_conn_string(str(db.path)) as saver:
        graph = mediplan(model, db, checkpointer=saver, retry_delay=0)
        events = list(graph.stream(payload, config, stream_mode="custom", subgraphs=True, durability="sync"))
        return graph.get_state(config), [e for _, e in events]


def query(label):
    return dict(goal=label, task_type="read_state", task_scope={"keys": ["project"]}, task_budget=8)


def answer():
    return ScriptedModel(reply(call("read_artifact", dict(key="project", revision=1, path=["count"]))), finish())


@pytest.mark.parametrize("fault,calls", [("timeout", 2), ("partial", 1), ("interrupted", 2),
                                        ("malformed", 1), ("403", 1), ("429", 2), ("503", 2)])
def test_transport_retries_and_repeated_failure_preserve_original_work(tmp_path, fault, calls):
    path = tmp_path / "test.sqlite3"
    db = Store(path)
    db.seed({"project": {"name": "眼科", "count": 1}})
    config = graph_config(uuid4().hex)
    work = None
    payload = query("只读当前科室")
    with patch("core.model.build_opener") as build:
        build.return_value.open.side_effect = offline(fault)
        for used in (1, 2):
            saved, events = invoke(Store(path), config, ApiyiModel("synthetic", "unused"), payload)
            assert saved.values["status"] == "failed" and saved.values["stop_reason"] == "model_error"
            assert [e["retrying"] for e in events if e["kind"] == "model_failed"] == [True]*(calls-1)+[False]
            assert build.return_value.open.call_count == calls*used
            assert TaskBudget(db).inspect(saved.values)["used"] == used
            assert saved.values["work_id"] == (work or saved.values["work_id"])
            work = saved.values["work_id"]
            ready, payload = continue_graph(saved, None)
            assert ready and saved.interrupts
            assert len(saved.values["messages"]) == 1
    done, _ = invoke(Store(path), config, answer(), payload)
    assert done.values["status"] == "completed" and done.values["work_id"] == work
    assert TaskBudget(db).inspect(done.values) == {"limit": 8, "used": 4, "remaining": 4}
    assert db.read(["project"]) == {"project": (1, {"name": "眼科", "count": 1})}
    with db.connection() as c:
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"


def test_wait_and_resume_do_not_cross_projects_or_threads(tmp_path):
    left, right = (Store(tmp_path / f"{i}.sqlite3") for i in range(2))
    config = graph_config(uuid4().hex)
    for n, db in enumerate((left, right), 1):
        db.seed({"project": {"name": "眼科", "count": n}})
    pending, _ = invoke(left, config, ScriptedModel(finish("needs_input", "请补充数量")), query("核实"))
    assert continue_graph(pending, None) == (False, None)
    with pytest.raises(ValueError):
        continue_graph(pending, "变更委托", {"task_type": "conversation"})
    isolated, _ = invoke(right, config, answer(), query("核对"))
    parallel, _ = invoke(left, graph_config(uuid4().hex), answer(), query("另一线程"))
    ready, command = continue_graph(pending, "确认检查眼科数量")
    assert ready
    done, _ = invoke(left, config, answer(), command)
    assert done.values["work_id"] == pending.values["work_id"]
    assert done.values["work_id"] not in {isolated.values["work_id"], parallel.values["work_id"]}
    for saved, expected in ((isolated, 2), (parallel, 1), (done, 1)):
        assert saved.values["status"] == "completed"
        row, = saved.values["evidence"]
        assert row["receipt"]["data"]["value"] == expected
    ready, command = continue_graph(done, "改为核查其他条件", {"task_type": "conversation"})
    assert ready
    new, _ = invoke(left, config, ScriptedModel(finish()), command)
    assert new.values["task_id"] == done.values["task_id"] and new.values["work_id"] != done.values["work_id"]
