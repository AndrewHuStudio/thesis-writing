from unittest.mock import patch

import pytest
from core.model import ApiyiModel, ModelError
from core.store import Store
from experiments.autonomy_guard.campus import CampusRun
from experiments.autonomy_guard.guard import BASE, NAME
from experiments.campus.schedule import request
from tools.group_brief import BRIEF, PROJECT


def native():
    return ApiyiModel(NAME, "offline-placeholder", custom_config=True, base_url=BASE)


def test_default_disabled():
    with pytest.raises(ModelError, match="approval_required"):
        CampusRun(native())


def test_wrong_route_or_project(tmp_path):
    from dataclasses import replace

    with pytest.raises(ModelError, match="unapproved_route"):
        CampusRun(replace(native(), base_url=BASE + "/other"), authorized=True)
    run = CampusRun(native(), authorized=True)
    store = Store(tmp_path / "changed")
    store.seed({PROJECT: request("S") | {"outside": "not allowed"}})
    with pytest.raises(ModelError, match="different_commission"):
        run.model("size", store)
    assert run.ledger.stopped and not run.ledger.attempts


@pytest.mark.parametrize("stage", ["design", "unknown"])
def test_wrong_stage_locks_run(tmp_path, stage):
    run = CampusRun(native(), authorized=True)
    store = Store(tmp_path / "size")
    store.seed({PROJECT: request("S")})
    with pytest.raises(ModelError, match="stage_order"):
        run.model(stage, store)
    assert run.ledger.stopped == "stage_rejected" and not run.ledger.attempts


def test_exhaustion_blocks_before_transport(tmp_path):
    run = CampusRun(native(), authorized=True)
    store = Store(tmp_path / "size")
    store.seed({PROJECT: request("S")})
    model = run.model("size", store)
    run.ledger.attempts = 20
    with pytest.raises(ModelError, match="request_limit"):
        model.complete([], [], None)
    assert run.ledger.stopped == "request_limit" and not run.meter
    with pytest.raises(ModelError, match="run_stopped"):
        model.complete([], [], None)


def test_failed_first_request_stops_both_stages_and_publishes_nothing(tmp_path):
    from experiments.autonomy_small.formal import pipeline

    campus = CampusRun(native(), authorized=True)
    with patch("core.model.build_opener") as opener:
        opener.return_value.open.side_effect = TimeoutError("request interrupted")
        with pytest.raises(ValueError, match="size stopped: transport_failed"):
            pipeline(tmp_path, campus=campus)
        opener.return_value.open.assert_called_once()
    assert campus.ledger.attempts == 1 and campus.ledger.stopped == "transport_failed"
    assert len(campus.meter) == 1 and campus.meter[0]["usage"] is None
    assert Store(tmp_path / "size.sqlite3").read([BRIEF])[BRIEF] == (0, None)
    assert not list(tmp_path.glob("design*"))
    assert not (tmp_path / "transfer.json").exists()


def test_changed_projection_does_not_reach_transport(tmp_path):
    campus = CampusRun(native(), authorized=True)
    store = Store(tmp_path / "size")
    store.seed({PROJECT: request("S")})
    model = campus.model("size", store)
    with patch("core.model.build_opener") as opener:
        model.history_budget({}, 1)
        with pytest.raises(ModelError):
            model.complete([], [], None)
        opener.assert_not_called()
    assert campus.ledger.stopped and not campus.ledger.attempts and not campus.meter
