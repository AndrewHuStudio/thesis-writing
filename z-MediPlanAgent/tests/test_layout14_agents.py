"""The tests run the real V2 graph offline. Only the language model is scripted."""

import json
from copy import deepcopy

import pytest

from core.store import Store
from core.tools import ToolError
from experiments.layout12.commissions import request
from experiments.layout14.live import run
from tools.layout14.agents import assess, brief_issues, bundle
from tools.layout_geometry.audit import fingerprint


@pytest.fixture(scope="module")
def experiment(tmp_path_factory):
    folder = tmp_path_factory.mktemp("agents") / "comparison"
    result = run(folder, request("V2", access="staff"), ["street", "forum"])
    artifacts = json.loads((folder / "artifacts.json").read_bytes())
    return result, artifacts


def test_roles_review_current_geometry_and_keep_the_rejected_revision(experiment):
    result, artifacts = experiment
    assert result["status"] == "completed" and result["accepted"] and not result["stale"]
    assert result["executions"] == {"analyst": 1, "topology": 1, "layout": 3, "reviewer": 2}
    assert result["revisions"]["selection"] == result["revisions"]["review"] == 2
    assert result["first_review"]["stale"] and result["first_review"]["verdict"] == "revise"
    assert result["first_review"]["changed_geometry"]
    report = artifacts["review"][1]
    assert report["sources"]["selection"] == 2 and not report["issues"]
    assert report["metrics"]["grid"]["grid_mode"] == "joint"
    assert report["metrics"]["grid"]["columns"] > 0
    rerouted = report["metrics"]["grid"]["rerouted"]
    assert rerouted["ok"] and rerouted["square_post_hits"] == 0
    assert len(rerouted["routes"]["full"]) == 12
    assert report["metrics"]["layout"]["rooms"] == artifacts["program"][1]["case"]["brief"]["rooms"]
    assert [c["form"] for c in result["comparison"]] == ["street", "forum"]


def test_independent_recheck_refuses_deleted_grid_even_if_plan_digest_is_recalculated(experiment):
    _, archived = experiment
    entries = deepcopy(archived)
    entries["project"] = [1, request("V2", access="staff"), False]
    chosen = entries["selection"][1]
    plan = entries["study"][1]["plans"][chosen["candidate"] - 1]
    del plan["grid"]
    chosen["digest"] = fingerprint(plan)
    args = {"decision": "test check", "verdict": "accept", "concerns": [], "return_to": "none"}
    with pytest.raises(ToolError, match="joint_columns_required"):
        assess(args, lambda keys: {k: entries[k][:2] for k in keys})


def test_revising_targets_cannot_weaken_or_replace_the_approved_room_schedule(experiment):
    _, entries = experiment
    approved = entries["program"][1]["case"]
    changed = deepcopy(approved)
    row = changed["schedule"][0]
    row.update(group="未委托", area=row["max_area"] + 1)
    issues = brief_issues(approved, changed)
    assert f"changed:row:{row['key']}" in issues
    assert f"changed:area:{row['key']}" in issues


def test_impossible_demand_stops_after_the_analyst_reports_a_blocker(tmp_path):
    client = request("TooSmall", access="staff")
    site = client["project"]["layout_site"]
    site["buildable_areas"][0]["polygon"]["exterior"] = [[5, 5], [10, 5], [10, 9], [5, 9]]
    result = run(tmp_path / "too_small", client, ["forum"])
    assert result["status"] == "blocked" and not result["accepted"]
    assert not any(result["revisions"].values())
    calls = json.loads((tmp_path / "too_small/calls.json").read_bytes())
    assert [c["tool"] for c in calls] == ["delegate", "develop_program", "finish", "finish"]


def test_missing_geometry_blocks_selection_and_approval(tmp_path):
    client = request("Tight", access="staff")
    site = client["project"]["layout_site"]
    site["buildable_areas"][0]["polygon"]["exterior"] = [[5, 5], [25, 5], [25, 85], [5, 85]]
    result = run(tmp_path / "no_fit", client, ["forum"])
    assert result["status"] == "blocked" and not result["accepted"]
    assert result["revisions"]["study"] == 1
    assert result["revisions"]["selection"] == result["revisions"]["review"] == 0
    assert not result["comparison"] and not result["executions"].get("reviewer")
    store = Store(tmp_path / "no_fit/project.sqlite3")
    (trial,) = store.read(["study"])["study"][1]["method"]["trials"]
    assert not trial["available"] and trial["issues"]
    runtime = bundle(None, store)
    assert "assess_plan" not in runtime.agents["layout"].tools
    assert "select_plan" not in runtime.agents["reviewer"].tools
    assert not runtime.agents["lead"].tools
