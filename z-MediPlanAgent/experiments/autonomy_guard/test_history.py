"""Air-gapped exchange checks. Optional local capture is copied, never resumed."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from checkpoint_storage import PackedCheckpoints
from core import context
from core.artifacts import byte_size
from core.model import ApiyiModel, ModelError, decode, encode
from experiments.autonomy_guard.campus import CampusRun
from experiments.autonomy_guard.exchange import Exchange
from experiments.autonomy_guard.test_campus import native, DECLARATION
from experiments.autonomy_small.closure import EXAMPLE_DECISION, SHARING
from experiments.autonomy_small.formal import pipeline
from mediplan import graph_config
from tools import clinical_program
from tools.group_brief import ALL


def synthetic():
    def call(index, name, args):
        fn = dict(name=name, arguments=encode(args))
        return dict(role="assistant", content="", tool_calls=[dict(type="function", id=index, function=fn)])
    return [call("read", "read_state", dict(keys=list(ALL))),
            call("publish", "program_ground_floor", dict(project_revision=1, expected_revision=0,
                 peak_hour=30, dwell_minutes=15, escorts=0.7, per_person=1.8, adjust=[],
                 sharing=SHARING, decision=EXAMPLE_DECISION))]


def replay(monkeypatch, tmp_path, replies, *, mutation=None, delta=None, pending=False):
    seen, differences = [], []
    original = Exchange.check

    def observe(self, state, messages, tools):
        if len(seen) == 1 and delta is not None:
            monkeypatch.setattr(context, "PAGE_PREVIEW_AT", byte_size(state["messages"][2]) + delta)
        if len(seen) == 2:
            history = state["messages"]
            for i, (full, sent) in enumerate(zip(history, messages[1:], strict=True)):
                if full != sent:
                    differences.append((i, byte_size(full), byte_size(sent), sent == context.preview_page(full, ALL)))
            if mutation:
                mutation(state, messages)
        return original(self, state, messages, tools)

    def mock(self, messages, tools, publish):
        seen.append(deepcopy(messages))
        if len(seen) > 2:
            if not pending:
                raise ModelError("end of offline probe")
            args = dict(status="completed", message=DECLARATION + " 未决条件")
            fn = dict(name="finish", arguments=encode(args))
            answer = dict(role="assistant", content="", tool_calls=[dict(type="function", id="end", function=fn)])
        else:
            answer = replies[len(seen)-1]
        return deepcopy(answer) | dict(usage=dict(prompt_tokens=11, completion_tokens=2, total_tokens=13))

    monkeypatch.setattr(Exchange, "check", observe)
    monkeypatch.setattr(ApiyiModel, "complete", mock)
    monkeypatch.setattr(clinical_program, "predict", lambda rooms: dict(model="Frequency", status="scored", candidates=[]))
    run = CampusRun(native(), authorized=True)
    with pytest.raises((ValueError, ModelError)):
        pipeline(tmp_path, campus=run)
    assert not (tmp_path / "design.sqlite3").exists()
    assert run.ledger.attempts == len(seen)
    return run, seen, differences


def assert_received(run, seen):
    assert len(seen) == 3, run.ledger.stopped
    assert seen[2][1:4] == seen[1][1:4]
    read = decode(seen[2][3]["content"])
    assert set(read) == {"tool", "ok", "call_id", "data"}
    assert read["data"]["project"]["revision"] == 1
    assert read["data"]["design_brief"]["revision"] == 0
    assert decode(seen[2][5]["content"])["data"] == {"key": "design_brief", "revision": 1}
    assert run.ledger.charged == 26 and run.meter[-1]["usage"] is None


@pytest.mark.parametrize("pending", [False, True])
def test_capture(monkeypatch, tmp_path, pending):
    if not os.environ.get("CAMPUS_CAPTURE"):
        pytest.skip("local paid-run evidence not bundled")
    folder = Path(os.environ["CAMPUS_CAPTURE"])
    db = shutil.copyfile(folder / "size.sqlite3", tmp_path / "isolated.sqlite3")
    task = json.loads((folder / "size.json").read_bytes())["task_id"]
    with SqliteSaver.from_conn_string(str(db)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        state = saver.get(graph_config(task))["channel_values"]
    assert state["result"] == "history_loss" and len(state["messages"]) == 5
    run, seen, differences = replay(monkeypatch, tmp_path, state["messages"][1::2], pending=pending)
    print("diff(index, full, projected, exact native)", differences, "stop", run.ledger.stopped)
    assert len(differences) == 1 and differences[0][0] == 2 and differences[0][3]
    if pending:
        assert run.ledger.stopped == "sizing_review" and len(seen) == 3
        assert not (tmp_path / "transfer.json").exists()
    else:
        assert_received(run, seen)
    assert seen[2][2::2] == state["messages"][1::2]
    assert decode(seen[2][3]["content"])["data"] == decode(state["messages"][2]["content"])["data"]


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_preview_boundary(monkeypatch, tmp_path, delta):
    run, seen, diff = replay(monkeypatch, tmp_path, synthetic(), delta=delta)
    assert bool(diff) == (delta < 0)
    assert_received(run, seen)


def test_pending(monkeypatch, tmp_path):
    run, seen, _ = replay(monkeypatch, tmp_path, synthetic(), pending=True)
    assert len(seen) == 3 and run.ledger.stopped == "sizing_review"


@pytest.mark.parametrize("fault", [
    "truncate", "missing", "order", "call_id", "revision", "extra", "forged_source",
    "task_id", "turn_id", "work_id", "agent", "unverified", "evidence", "raw",
])
def test_invalid_projection_never_reaches_transport(monkeypatch, tmp_path, fault):
    def change(state, messages):
        preview = decode(messages[3]["content"])
        if fault == "truncate":
            messages[3]["content"] = messages[3]["content"][:-1]
        elif fault == "missing":
            del messages[3]
        elif fault == "order":
            messages[3], messages[5] = messages[5], messages[3]
        elif fault in ("task_id", "turn_id", "work_id", "agent"):
            state[fault] = "other"
        elif fault == "raw":
            messages[3] = deepcopy(state["messages"][2])
        elif fault == "evidence":
            state["evidence"][0]["task_id"] = "other"
        elif fault == "unverified":
            del state["evidence"][0]
        elif fault == "forged_source":
            # This changes neither the native preview nor the apparent match to evidence.
            source = state["messages"][2]
            row = decode(source["content"])
            row["data"]["project"]["value"]["gross"][0] += 1
            state["evidence"][0]["receipt"]["data"] = deepcopy(row["data"])
            source["content"] = encode(row)
        else:
            if fault == "revision":
                preview["artifacts"][0]["revision"] += 1
            else:
                preview[fault] = "unexpected"
            messages[3]["content"] = encode(preview)
    run, seen, diff = replay(monkeypatch, tmp_path, synthetic(), mutation=change)
    assert len(diff) == 1 and diff[0][3]
    assert len(seen) == 2 and run.ledger.stopped and run.ledger.charged == 26
