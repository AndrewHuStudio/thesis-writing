from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.budget import TaskBudget
from core.store import Store
from core.token_budget import TokenBudget
from mediplan import continue_graph, graph_config, mediplan
from unittest.mock import patch
from core.model import ApiyiModel


def run(path, model, task, *, config=None):
    config = config or graph_config(str(uuid4()))
    store = Store(path)
    with SqliteSaver.from_conn_string(str(path)) as saver, tracing_context(enabled=False):
        graph = mediplan(model, store, checkpointer=saver, retry_delay=0)
        events = list(graph.stream(task, config, version="v1", stream_mode="custom",
                                   subgraphs=True, durability="sync"))
        state = graph.get_state(config)
    return state, [event for _, event in events], TokenBudget(store).inspect(state.values)


def test_reservation_blocks_transport_if_bound_is_missing_or_too_large(tmp_path):
    for ceiling, reason in ((None, "missing_request_bound"), (31, "insufficient_tokens")):
        model = ApiyiModel("budget", "unused", max_input_tokens=30 if ceiling else None, max_output_tokens=1)
        with patch("core.model.build_opener") as opener:
            snapshot, events, _ = run(tmp_path / f"{ceiling}.sqlite3", model,
                                      {"goal": "Budget probe", "task_type": "conversation", "task_tokens": 30})
            opener.assert_not_called()
        assert snapshot.values["stop_reason"] == "token_budget"
        assert snapshot.interrupts and snapshot.interrupts[0].value["detail"]["kind"] == reason
        assert events[-1]["kind"] == "token_budget_stopped"


def test_retry_preserves_unreported_charge_and_requires_extension(tmp_path):
    path = tmp_path / "resume.sqlite3"
    config = graph_config(str(uuid4()))
    model = ApiyiModel("budget", "unused", max_input_tokens=19, max_output_tokens=1)
    with patch("core.model.build_opener") as opener:
        opener.return_value.open.side_effect = TimeoutError()
        paused, _, budget = run(path, model, {"goal": "Budget probe", "task_type": "conversation",
                                             "task_tokens": 30}, config=config)
        assert opener.return_value.open.call_count == 1
    assert paused.interrupts and paused.values["status"] == "limit_reached"
    assert paused.values["pause_detail"]["kind"] == "insufficient_tokens"
    assert budget["unreconciled"] == 20
    assert continue_graph(paused, None) == (False, None)
    ready, resume = continue_graph(paused, None, additional_tokens=10)
    assert ready
    with patch("core.model.build_opener") as opener:
        opener.return_value.open.side_effect = ValueError("invalid response")
        resumed, _, budget = run(path, model, resume, config=config)
        assert opener.return_value.open.call_count == 1
    assert resumed.values["status"] == "failed" and resumed.values["work_id"] == paused.values["work_id"]
    assert budget["limit"] == budget["charged"] == budget["unreconciled"] == 40
    assert budget["attempts"] == 2
    ledger = TokenBudget(Store(path))
    assert ledger.extend(paused.values, 10) == budget
    with pytest.raises(ValueError, match="different token grant"):
        ledger.extend(paused.values, 11)


def test_provider_bound_violation_blocks_all_roles_after_reopen(tmp_path):
    path = tmp_path / "budget.sqlite3"
    store = Store(path)
    state = dict(work_id="work", task_id="lead", turn_id="turn", steps=0, task_token_limit=55)
    TaskBudget(store).claim(state)
    ledger = TokenBudget(store)
    key, _ = ledger.reserve(state, 1, 20)
    assert ledger.settle(state, key, dict(input_tokens=19, output_tokens=2, total_tokens=21))["bound_exceeded"]
    reopened = TokenBudget(Store(path))
    for role in ("lead", "analyst", "topology", "layout"):
        key, view = reopened.reserve(state | {"task_id": role}, 2, 10)
        assert key is None and view["reservation_failure"] == "provider_bound_exceeded"
        assert view["charged"] == 21 and view["attempts"] == 1


def test_parallel_reservations_and_crash_replays_cannot_double_send(tmp_path):
    store = Store(tmp_path / "test.sqlite3")
    state = {"task_id": "parent", "work_id": "work", "turn_id": "turn", "steps": 0, "task_token_limit": 25}
    TaskBudget(store).claim(state)
    ledger = TokenBudget(store)

    def claim(name):
        return ledger.reserve(state | {"task_id": name}, 1, 20)[0]

    with ThreadPoolExecutor(2) as pool:
        claims = list(pool.map(claim, ("child_a", "child_b")))
    identifier, = [item for item in claims if item is not None]
    ledger.settle(state, identifier, {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7})
    prior = state | {"task_id": "child_a" if claims[0] else "child_b"}
    assert ledger.reserve(prior, 1, 15)[0] is None
    assert ledger.inspect(state)["attempts"] == 1
