"""Offline only. Scripted test replies are never design evidence."""
from functools import partial
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from core.artifacts import validate_value
from core.store import Store
from core.workspace import ROOT, TEMP, prepare_workspace
from experiments.campus.schedule import request
from tools.campus import analyst_tool
from tools.group_brief import BRIEF, PROJECT
from tools.group_design import ARTIFACTS, handoff
from experiments.autonomy_small.formal import freeze, pipeline, stage


@pytest.mark.parametrize("caps,reason", [
    ([], "unverified_token_bounds"),
    (["--authorized-tokens", "60000", "60000"], "missing_request_bound"),
])
def test_empty_config_stops_before_design(caps, reason):
    result = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-m", "experiments.autonomy_small.formal", *caps],
        cwd=ROOT, env=dict(os.environ, LANGSMITH_TRACING="false"),
        capture_output=True, encoding="utf8", timeout=60,
    )
    assert result.returncode == 2 and reason in result.stderr
    out = Path(result.stdout.strip())
    ledger = json.loads((out / "ledger.json").read_bytes())
    assert ledger["attempts"] == ledger["charged"] == 0 and ledger["stopped"]
    assert Store(out / "size.sqlite3").read([BRIEF])[BRIEF] == (0, None)
    assert not list(out.glob("design*")) and not (out / "floor.pdf").exists()


def test_simulated_two_stage_transport(monkeypatch, tmp_path):
    """Test only the orchestration boundary. Production Guard rejects unreviewed history."""
    from core.model import ApiyiModel, ModelError
    from experiments.autonomy_guard import guard
    from experiments.autonomy_small.closure import EXAMPLE_DECISION, SHARING

    seen = []

    def synthetic(self, messages, tools, publish):
        def once():
            seen.append((self.stage, self.ledger))
            if self.stage == "design":
                raise ModelError("test timeout", retryable=True)
            if len(seen) == 1:
                name = "program_ground_floor"
                args = dict(project_revision=1, expected_revision=0, peak_hour=30, dwell_minutes=15,
                            escorts=0.7, per_person=1.8, adjust=[], sharing=SHARING, decision=EXAMPLE_DECISION)
            else:
                name, args = "finish", dict(status="completed",
                                            message="design_brief@1|project@1|all_recorded|pending=0")
            assert name in {t["function"]["name"] for t in tools}
            call = dict(id=str(len(seen)), type="function",
                        function=dict(name=name, arguments=json.dumps(args)))
            return dict(role="assistant", content="", tool_calls=[call],
                        usage=dict(prompt_tokens=5, completion_tokens=3, total_tokens=8))
        return self.ledger._attempt((6, 4), once)

    monkeypatch.setattr(ApiyiModel, "complete", lambda *a: pytest.fail("unguarded transport"))
    monkeypatch.setattr(guard.Guard, "complete", synthetic)
    monkeypatch.setattr(guard.Guard, "token_reservation", 10)
    with pytest.raises(ValueError, match="design stopped: transport_failed"):
        pipeline(tmp_path, 100, 100)
    assert [name for name, _ in seen] == ["size", "size", "design"]
    book = seen[0][1]
    assert all(ledger is book for _, ledger in seen)
    assert (book.attempts, book.charged, book.stopped) == (3, 26, "attempt_failed")
    with pytest.raises(ValueError, match="run_stopped"):
        stage(tmp_path, "design", request("S"), 100, book)
    assert not (tmp_path / "floor.pdf").exists()


def test_local_capacity_publication_checks_versions_only():
    from agents.group_design import progress

    prepare_workspace()
    with tempfile.TemporaryDirectory(dir=TEMP) as folder:
        store = Store(Path(folder) / "capacity.sqlite3")
        raw = request("S")
        store.seed({PROJECT: raw})
        tool = analyst_tool(raw)
        params = dict(project_revision=1, expected_revision=0, peak_hour=24, dwell_minutes=15,
                      escorts=0.7, per_person=1.8, adjust=[], sharing="未调整原始需求",
                      decision="仅用于交接测试的容量参数，无角色执行。")
        store.publish("capacity-test", key=BRIEF, expected_revision=0, request=params,
                      produce=partial(tool.run, params),
                      validate=partial(validate_value, BRIEF, ARTIFACTS[BRIEF]))
        p = freeze(store, raw, 1)
        assert (len(p["rooms"]), len(p["trips"]), p["brief"]["lobby"]) == (28, 8, 20)
        scope = dict(completion_type="requirements", completion_scope={"operation": "program"})
        assert not progress(store, scope)["ready"]  # Direct tool output has no agent evidence.
        with pytest.raises(ValueError, match="Need current design_brief"):
            freeze(store, raw, 2)
        with pytest.raises(ValueError, match="Changed commission"):
            freeze(store, raw | {"gross": [650, 900]}, 1)
        with pytest.raises(ValueError, match="Need current floor_layout"):
            handoff(store)
