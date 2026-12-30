"""The outbound history must match the current task, authorized read and source."""
from copy import deepcopy

import pytest

from core.model import ModelError, encode
from core.store import Store
from experiments.autonomy_guard.exchange import Exchange, GOALS, read_state
from experiments.campus.schedule import request
from tools.group_brief import PROJECT


@pytest.mark.parametrize("fault", ["none", "incomplete", "turn", "work", "agent", "arguments",
                                   "forged_source", "extra", "revision", "id", "order", "missing"])
def test_read_history_is_bound_to_current_evidence(tmp_path, fault):
    raw = request("S")
    store = Store(tmp_path / "history")
    store.seed({PROJECT: raw})
    exchange = Exchange("size", store, raw)
    state = dict(agent="analyst", task_id="task", turn_id="turn", work_id="work", steps=0,
                 goal=GOALS["size"], completion_scope={"operation": "program"}, parent_task_id=None,
                 completion_type="requirements", messages=[dict(role="user", content=GOALS["size"])])
    tools = exchange._task(state)
    args = {"keys": [PROJECT]}
    call = dict(id="read", type="function", function=dict(name="read_state", arguments=encode(args)))
    record = dict(role="assistant", content="", tool_calls=[call])
    exchange.record(state, record | {"usage": None}, [t.definition() for t in tools.values()])
    data = read_state(store.read, [PROJECT], exchange.registry.published_keys, describe=store.describe)
    if fault == "forged_source":
        data[PROJECT]["value"]["gross"][0] += 1
    evidence = dict(task_id="task", agent="analyst", call_id="read", tool="read_state",
                    arguments=args, receipt=dict(ok=True, data=deepcopy(data)))
    receipt = dict(ok=True, tool="read_state", call_id="read", data=data)
    if fault == "extra":
        receipt["extra"] = True
    if fault == "revision":
        data[PROJECT]["revision"] += 1
    state.update(steps=1, evidence=[evidence])
    state["messages"].extend([record, dict(role="tool", tool_call_id="read", content=encode(receipt))])
    if fault == "turn":
        state["turn_id"] = "other"
    if fault == "work":
        state["work_id"] = "other"
    if fault == "agent":
        evidence["agent"] = "layout"
    if fault == "arguments":
        evidence["arguments"] = {}
    if fault == "incomplete":
        state["messages"].pop()
    if fault == "id":
        state["messages"][-1]["tool_call_id"] = "other"
    if fault == "order":
        state["messages"][1:] = reversed(state["messages"][1:])
    if fault == "missing":
        state["evidence"].clear()
    if fault == "none":
        exchange._task(state)
        assert exchange._history(state) == state["messages"]
        assert len(exchange.approved_reads) == 1
    else:
        with pytest.raises((ModelError, ValueError)):
            exchange._task(state)
            exchange._history(state)
        assert not exchange.approved_reads
