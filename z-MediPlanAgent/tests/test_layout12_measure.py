"""Summary denominators count issued commissions and retain missing journeys."""

import json

import pytest

from experiments.layout12.measure import (
    compare,
    diversity,
    paired,
    process,
    statistics,
    verify_schedule,
)


def test_missing_not_treated_as_zero_and_pair_failures_retained():
    left = {"A": {"patient_m": 20}, "B": {"patient_m": 100}, "C": None, "D": {}}
    right = {"A": {"patient_m": 15}, "B": None, "C": {"patient_m": 16}, "D": {"staff_m": 3}}
    changes = paired(left, right)
    assert changes["total"] == 4
    assert changes["unmatched"] == ["B", "C"]
    assert changes["matched"] == 2
    item = changes["metrics"]["patient_m"]
    assert item["n"] == 1 and item["delta"] == -5 and item["down"] == 1
    assert statistics(list(right.values()))["patient_m"]["n"] == 2


def test_same_network_with_different_form_label_not_counted_as_new_graph():
    first = {"structure": "x", "cycles": 2, "form": "street", "direct_wait": 4}
    second = first | {"form": "forum"}
    third = first | {"cycles": 3, "structure": "y"}
    d = diversity([first, second, third])
    assert d["pairs"] == 3 and d["structure"] == d["cycles"] == 2
    assert d["direct_wait"] == 0


def test_net_area_must_match_each_room_and_not_only_the_sum():
    request = [{"name": "A", "kind": "office", "group": "A", "area": 12, "count": 2}]
    rooms = [{"name": "A", "kind": "office", "group": "A", "id": f"R001-{i:02}", "target": 12, "net": 12,
                  "clear": [0, 0, 3, 4]} for i in (1, 2)]
    assert verify_schedule(request, rooms) == 0
    rooms[0].update(net=15, clear=[0, 0, 3, 5])
    rooms[1].update(net=9, clear=[0, 0, 3, 3])
    with pytest.raises(ValueError, match="area"):
        verify_schedule(request, rooms)


def test_preflight_failure_has_a_row_without_inventing_a_first_trial(tmp_path):
    folder = tmp_path / "bad"
    folder.mkdir()
    result = {"id": "bad", "mode": "blind", "ok": False, "error": "conflicting brief"}
    (folder/"result.json").write_text(json.dumps(result), encoding="utf8")
    rows, case = process(tmp_path, "blind", "bad", {}, {})
    assert len(rows) == 1 and not rows[0]["first_trial"] and rows[0]["trial"] == 0
    assert case["trial_count"] == 0 and case["case_error"] == result["error"]
    assert not case["case_ok"] and not case["ranked"]


def test_comparison_uses_same_commission_without_resize_and_top_rank_only():
    a = {"request_hash": "same", "ranked": [{"metrics": {"patient_m": 20, "structure": "a"}}]}
    b = {"request_hash": "same", "ranked": [{"metrics": {"patient_m": x, "structure": "b"}} for x in (22, 5)]}
    off = {"mode": "off", "cases": {"Base":a}}
    on = {"mode": "open", "cases": {"Base":b, "Resize":b}}
    d = compare({"open":on, "off":off})["off → open"]
    assert d["total"] == 1 and d["metrics"]["patient_m"]["delta"] == 2
    assert d["changed_structure"] == ["Base"]
    b["request_hash"] = "changed"
    with pytest.raises(ValueError, match="request mismatch"):
        compare({"open":on, "off":off})
