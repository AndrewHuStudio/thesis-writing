"""Offline handoff regression tests for the small experiment."""
import json

import pytest

from experiments.autonomy_local import run
from experiments.campus.schedule import request
from layout_engine.validation import fingerprint
from tools.campus import expand


def sample():
    args = dict(adjust=[], project_revision=1, expected_revision=0,
                decision=json.dumps(dict(project=1, brief=1, capacity=[54, 25, 1, 1.8],
                                         changes=[], pending=[], basis="规划假设")),
                sharing="沿用原委托，不新增共享或通行授权。",
                peak_hour=54, dwell_minutes=25, escorts=1, per_person=1.8)
    return expand(request("S"), args)


def test_read_preserves_published_brief(tmp_path):
    p = sample()
    path = tmp_path / "input.json"
    path.write_text(json.dumps(dict(project=p, sha256=fingerprint(p), publication={"revision": 1})))
    assert run.read(path) == p
    with pytest.raises(ValueError, match="peak"):
        run.read(path, 36)
