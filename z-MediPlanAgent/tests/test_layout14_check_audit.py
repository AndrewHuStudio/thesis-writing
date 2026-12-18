"""Read-only batch replay using synthetic files. No formal batch or model call."""

import json

from experiments.layout14.audit import inspect_folder, review_routes, summarize
from experiments.layout14.audit_distance import comparison, mask
from tests.test_layout12_review import slab
from tools.layout12.review import audit
from tools.layout14.check import inspect


def save_case(folder):
    case, plan = slab()
    plan["grid"] = {"x": [], "y": [], "columns": [], "mode": "free"}
    report = audit(case, plan)
    check = inspect(case, plan, report)
    for stem, data in [("input", case), ("r01", plan), ("review01", report), ("check", check)]:
        (folder / f"{stem}.json").write_text(json.dumps(data), "utf8")
    return case, plan, report


def test_audit_detects_changed_receipts_and_preserves_original_files(tmp_path):
    _, _, report = save_case(tmp_path)
    row = inspect_folder(tmp_path)
    assert row["accepted"] and not row["mismatch"]
    assert row["witness"]["crossings"] > 0
    assert row["witness"]["boundary_delta_m"] == 0
    report["metrics"]["staff_wait"] += 1
    report["routes"]["patient"][0]["points"][0][0] += 1
    f = tmp_path / "review01.json"
    f.write_text(json.dumps(report), "utf8")
    before = f.read_bytes()
    row = inspect_folder(tmp_path)
    assert "review01.metrics.staff_wait" in row["mismatch"]
    assert "review01.routes" in row["mismatch"]
    assert not row["accepted"] and before == f.read_bytes()


def test_ordered_door_witness_fails_when_a_route_changes(tmp_path):
    _, plan, report = save_case(tmp_path)
    route = report["routes"]["patient"][0]
    route["doors"][0] = next(d["id"] for d in plan["doors"] if d["id"] != route["doors"][0])
    route["length_m"] += 1.2
    check = review_routes(plan, report)
    assert check["wrong_portal"] >= 1 and check["length_errors"] == 1


def test_shape_pairs_ignore_turn_and_mirror_and_retain_real_change():
    def plan(*rects):
        return {"rooms": [{"box": b} for b in rects]}

    a = mask(plan((0, 0, 2, 3), (2, 0, 4, 1)))
    b = mask(plan((1, 3, 4, 5), (1, 5, 2, 7)))
    c = mask(plan((1, 3, 4, 7)))
    values = comparison([a, b, c])
    assert values["pairs"] == 3 and values["near_duplicate_pairs"] == 1
    assert 0 < values["median_distance"] < 1


def test_failed_runs_count_in_denominator(tmp_path):
    row = inspect_folder(tmp_path)
    assert row["status"] == "missing_plan"
    totals = summarize([row])
    assert totals["accepted"] == 0 and totals["attempted"] == 1


def test_altered_trial_selection_is_not_a_clean_reproduction(tmp_path):
    save_case(tmp_path)
    (tmp_path / "result.json").write_text(
        json.dumps({"ok": False, "issues": ["late override"], "digest": "fake"}), "utf8"
    )
    row = inspect_folder(tmp_path)
    assert {"result.ok", "result.issues", "result.digest"} <= set(row["mismatch"])
    assert not row["accepted"]


def test_archived_failure_reason_survives_even_if_no_entities_exist(tmp_path):
    (tmp_path / "result.json").write_text(
        json.dumps({"ok": False, "issues": ["site: no translation"]}), "utf8"
    )
    row = inspect_folder(tmp_path)
    assert not row["accepted"] and row["issues"] == ["site: no translation"]
    assert summarize([row])["issues"] == {"site": 1}
