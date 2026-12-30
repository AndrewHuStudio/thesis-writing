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
from experiments.autonomy_guard.guard import Ledger
from experiments.autonomy_small.formal import freeze, stage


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

def test_stopped_ledger_refuses_design_before_opening_stage(tmp_path):
    ledger = Ledger()
    ledger.stop("attempt_failed")
    with pytest.raises(ValueError, match="run_stopped"):
        stage(tmp_path, "design", {}, None, ledger)
    assert ledger.attempts == ledger.charged == 0
    assert not list(tmp_path.iterdir())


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
