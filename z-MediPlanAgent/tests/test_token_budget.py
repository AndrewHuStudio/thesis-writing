from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langsmith import tracing_context

from core.budget import TaskBudget
from core.model import ModelError
from core.store import Store
from core.token_budget import TokenBudget
from mediplan import continue_graph, graph_config, mediplan
from test_runtime import ScriptedModel, call, delegate, finish, reply


def used(response, prompt=5, output=2):
    return response | {"usage": {"prompt_tokens": prompt, "completion_tokens": output,
                                 "total_tokens": prompt + output}}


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
        model = ScriptedModel()
        model.token_reservation = ceiling
        snapshot, events, _ = run(tmp_path / f"{ceiling}.sqlite3", model,
                                  {"goal": "Budget probe", "task_type": "conversation", "task_tokens": 30})
        assert not model.requests
        assert snapshot.values["stop_reason"] == "token_budget"
        assert snapshot.interrupts and snapshot.interrupts[0].value["detail"]["kind"] == reason
        assert events[-1]["kind"] == "token_budget_stopped"


def test_retry_reserves_separately_and_reuses_saved_budget_after_reopen(tmp_path):
    path = tmp_path / "probe.sqlite3"
    config = graph_config(str(uuid4()))
    model = ScriptedModel(ModelError("Connection failed", retryable=True),
                          used(finish("needs_input", "Confirm owner scope")))
    model.token_reservation = 20
    interrupted, _, total = run(path, model, {"goal": "Budget probe", "task_type": "conversation",
                                             "task_tokens": 46}, config=config)
    assert interrupted.interrupts
    assert total["charged"] == 27 and total["unreconciled"] == 20
    assert total["reported"] == 7
    followup = ScriptedModel()
    followup.token_reservation = 20
    resolved, _, after = run(path, followup, Command(resume="Owner response"), config=config)
    assert resolved.values["stop_reason"] == "token_budget"
    assert not followup.requests
    assert total == after


def test_budget_shared_across_lead_and_specialist(tmp_path):
    path = tmp_path / "probe.sqlite3"
    Store(path).seed({"area_schedule": [{"id": "a", "count": 1, "target_net_m2": 10}]})
    model = ScriptedModel(used(delegate("Review this schedule")),
                          used(reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1}))))
    model.token_reservation = 20
    task = {"goal": "Review existing areas", "task_type": "area_analysis",
            "task_scope": {"schedules": ["area_schedule"]}, "task_tokens": 30}
    resolved, events, total = run(path, model, task)
    assert resolved.values["stop_reason"] == "token_budget"
    assert [event["agent"] for event in events if event["kind"] == "model_finished"] == ["lead", "analyst"]
    assert total["attempts"] == 2 and total["charged"] == 14


def test_token_pause_can_authorize_more_tokens_without_restarting_work(tmp_path):
    path = tmp_path / "resume.sqlite3"
    config = graph_config(str(uuid4()))
    model = ScriptedModel(ModelError("Connection failed", retryable=True))
    model.token_reservation = 20
    paused, _, budget = run(path, model, {"goal": "Budget probe", "task_type": "conversation",
                                         "task_tokens": 30}, config=config)
    assert paused.interrupts and paused.values["status"] == "limit_reached"
    assert paused.values["pause_detail"]["kind"] == "insufficient_tokens"
    assert budget["unreconciled"] == 20
    assert continue_graph(paused, None) == (False, None)
    ready, resume = continue_graph(paused, None, additional_tokens=10)
    assert ready
    resumed_model = ScriptedModel(used(finish()))
    resumed_model.token_reservation = 20
    completed, _, budget = run(path, resumed_model, resume, config=config)
    assert completed.values["status"] == "completed"
    assert completed.values["work_id"] == paused.values["work_id"]
    assert budget["limit"] == 40 and budget["charged"] == 27
    assert budget["attempts"] == 2 and budget["unreconciled"] == 20
    ledger = TokenBudget(Store(path))
    assert ledger.extend(paused.values, 10) == budget
    with pytest.raises(ValueError, match="different token grant"):
        ledger.extend(paused.values, 11)


def test_provider_bound_violation_stops_before_executing_reply(tmp_path):
    model = ScriptedModel(used(finish(), 20, 2))
    model.token_reservation = 20
    snapshot, events, total = run(tmp_path / "probe.sqlite3", model,
                                  {"goal": "Budget probe", "task_type": "conversation", "task_tokens": 30})
    assert snapshot.values["stop_reason"] == "token_budget"
    assert snapshot.values["pause_detail"]["kind"] == "provider_bound_exceeded"
    assert continue_graph(snapshot, None) == (False, None)
    with pytest.raises(ValueError, match="insufficient-token"):
        continue_graph(snapshot, None, additional_tokens=100)
    assert total["bound_exceeded"] and total["charged"] == 22
    assert not any(event["kind"] == "tool_result" for event in events)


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
