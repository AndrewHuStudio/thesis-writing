"""Regression for the repeated geometry observed on the live second study."""

import pytest

from core.store import Store
from core.tools import ToolError
from tools.layout18.agents import bundle
from tools.layout_geometry.audit import fingerprint


def test_reviewed_geometry_cannot_be_selected_again_under_a_new_revision(tmp_path):
    tool = bundle(None, Store(tmp_path / "selection.sqlite3")).tools["select_plan"]
    fields = ("rooms", "doors", "grid", "furniture", "windows")
    plan = {k: [] for k in fields} | {"revision": 1}
    geom = fingerprint([plan[k] for k in fields])
    alternative = plan | {"doors": [{"id": "D1", "spaces": ["r1", "r2"]}]}
    study = {"plans": [plan | {"revision": 2}, alternative], "comparison": [{}, {}]}
    data = {
        "project": (1, {}),
        "program": (2, {}),
        "organization": (1, {}),
        "study": (2, study),
        "review": (1, {"verdict": "revise", "geometry": geom}),
    }

    def read(keys):
        return {k: data[k] for k in keys}

    args = {"candidate": 1, "decision": "比较退回后的两案"}
    with pytest.raises(ToolError) as failure:
        tool.run(args, read)
    assert failure.value.code == "unchanged_geometry"
    assert tool.run(args | {"candidate": 2}, read)["digest"] == fingerprint(alternative)
    data["review"] = (0, None)
    assert tool.run(args, read)["sources"]["study"] == 2
