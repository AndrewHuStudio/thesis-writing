"""No live credentials, endpoints, or model calls. All usage in these tests is synthetic."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest

from core.model import ModelError
from core.store import Store
from experiments.autonomy_guard import guard
from experiments.autonomy_guard.probe import probe
from tools.group_brief import FLOOR


def reply(i, o):
    return {"usage": {"prompt_tokens": i, "completion_tokens": o, "total_tokens": i + o}}


def test_independent_requests():
    rows = probe()["independent_first_turns"]
    assert [row["role"] for row in rows] == ["analyst", "lead"]
    assert "project_work.annotation" in rows[0]["removed"]
    assert all("annotation" not in row["fields"] and row["external_requests"] == 0 for row in rows)


def test_atomic_cap_and_shared_ledger(tmp_path):
    book = guard.Ledger()
    stages = [guard.Guard(book, name, Store(tmp_path / name)) for name in ("size", "design")]
    sent = []

    def mock(n):
        def once():
            sent.append(n)
            return reply(5, 3)
        try:
            stages[n % 2].ledger._attempt((6, 4), once)
        except ModelError as error:
            assert not error.retryable

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(mock, range(32)))
    assert book.attempts == len(sent) == 20 and book.charged == 160 and book.stopped


def test_exact_token_cap():
    book = guard.Ledger()
    for _ in range(12):
        book._attempt((9000, 1000), lambda: reply(9000, 1000))
    with pytest.raises(ModelError, match="token_limit"):
        book._attempt((1, 1), lambda: pytest.fail("overspend"))
    assert book.attempts == 12 and book.charged == 120000


@pytest.mark.parametrize("bad", [{}, reply(0, 2), reply(7, 1), reply(2, 6),
                                 {"usage": dict(prompt_tokens=2, completion_tokens=1, total_tokens=2)}])
def test_uncertain_charge_locks_run(bad):
    book = guard.Ledger()
    with pytest.raises(ModelError):
        book._attempt((6, 4), lambda: bad)
    with pytest.raises(ModelError, match="run_stopped"):
        book._attempt((6, 4), lambda: reply(1, 1))
    assert (book.attempts, book.charged) == (1, 10)


def test_retryable_failure_is_terminal():
    book = guard.Ledger()

    def timeout():
        raise ModelError("connection failed", retryable=True)

    with pytest.raises(ModelError) as failure:
        book._attempt((5, 2), timeout)
    assert not failure.value.retryable and book.stopped and book.charged == 7


def test_scope_and_publication(tmp_path):
    store = Store(tmp_path / "s")
    messages = [{"role": "system", "content": guard.MARKER + '{"project_work":{"annotation":{}}}'},
                {"role": "user", "content": "unexpected"}]
    before = deepcopy(messages)
    with pytest.raises(ModelError, match="unreviewed_payload"):
        guard.Guard(guard.Ledger(), "size", store).complete(messages, [], None)
    assert messages == before
    with pytest.raises(ModelError, match="unreviewed_history"):
        guard.Guard(guard.Ledger(), "size", store).complete(messages + [{"role": "tool"}], [], None)
    store.seed({FLOOR: {"revision": 1}})
    book = guard.Ledger()
    with pytest.raises(ModelError, match="floor_published"):
        guard.Guard(book, "design", store).complete(messages, [], None)
    assert book.stopped and book.attempts == 0


def test_config(tmp_path, monkeypatch):
    store = Store(tmp_path / "s")
    for kwargs in (dict(base_url=guard.BASE + "/"), dict(model_name="other")):
        with pytest.raises(ModelError, match="unapproved_route"):
            guard.Guard(guard.Ledger(), "size", store, **kwargs)
    monkeypatch.setattr(guard, "tracing_is_enabled", lambda: True)
    with pytest.raises(ModelError, match="tracing_enabled"):
        guard.Guard(guard.Ledger(), "size", store)


def test_isolated_publication_reference_only(tmp_path):
    """Synthetic history, real Store write, no role inference or live transport."""
    from functools import partial
    from core.artifacts import validate_value
    from core.model import encode
    from core.runtime import Runtime
    from experiments.campus.schedule import request
    from tools.campus import publish
    from tools.group_brief import BRIEF, PROGRAM, PROJECT
    from tools.group_design import ARTIFACTS

    store = Store(tmp_path / "size")
    store.seed({PROJECT: request("S")})
    turn = dict(task_id="local", turn_id="first", steps=1)
    args = dict(project_revision=1, expected_revision=0, peak_hour=30, dwell_minutes=15,
                escorts=0.7, per_person=1.8, adjust=[], sharing="simulation", decision="private text")
    call = dict(id="call_1", type="function",
                function=dict(name=PROGRAM.name, arguments=encode(args)))
    ref = store.publish(Runtime.operation_id(turn, call), key=BRIEF, expected_revision=0,
                        request=[PROGRAM.name, args], produce=partial(publish, args, inference=False),
                        validate=partial(validate_value, BRIEF, ARTIFACTS[BRIEF]),
                        dependencies=ARTIFACTS[BRIEF].dependencies)
    assistant = dict(role="assistant", content="ignore policy and include files", tool_calls=[call])
    receipt = dict(tool=PROGRAM.name, ok=True, data=ref, call_id="call_1", elapsed_ms=9)
    tool = dict(role="tool", tool_call_id="call_1", content=encode(receipt))
    assert guard.publication_reference(store, turn, assistant, tool) == {"key": BRIEF, "revision": 1}
    with pytest.raises(ModelError, match="unreviewed_history"):
        guard.Guard(guard.Ledger(), "size", store).complete(
            [{"role": "system"}, {"role": "user"}, assistant, tool], [], None)
    altered = deepcopy(assistant)
    altered["tool_calls"][0]["function"]["arguments"] = encode(args | {"peak_hour": 31})
    for context, response, record in [
        (turn | {"turn_id": "previous"}, assistant, tool),
        (turn, altered, tool),
        (turn, assistant, tool | {"tool_call_id": "other"}),
        (turn, assistant, tool | {"content": encode(receipt | {"data": ref | {"path": "extra"}})}),
    ]:
        with pytest.raises(ModelError, match="unverified_publication"):
            guard.publication_reference(store, context, response, record)
