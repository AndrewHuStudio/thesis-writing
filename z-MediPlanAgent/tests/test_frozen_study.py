"""Offline regression over published decisions. No service access."""

from experiments.phase20.analysis import all_cases, compare
from experiments.phase20.atlas import inputs
from experiments.circulation.quality import usage


def test_design_receipts_reconstruct_and_keep_the_mistakes():
    data = inputs()
    assert [d["label"] for d in data["designs"]] == ["C10", "C11", "C12"]
    old1, old2, old3, a, b, c = all_cases(data["designs"])
    metrics = [compare(v) for v in [old1, old2, old3, a, b, c]]
    assert [m["two_clinic"] for m in metrics] == [6, 6, 6, 0, 0, 0]
    assert [m["branch"] for m in metrics[3:]] == [2, 5, 1]
    assert [m["common_pairs"] for m in metrics] == [0, 0, 0, 6, 16, 8]
    assert metrics[0]["clean"] and not metrics[0]["common_pairs"]
    assert metrics[3]["flows"]["patient"][0] == 305.63
    assert metrics[-1]["handover"] == 5.25
    assert metrics[-1]["staff_wait"] == 38
    seen = usage(b["problem"], b["plan"], b["check"])
    assert seen["travel_by_task"]["patient"]["outside_m"] == 238.77
    assert seen["incl_waiting_ratio"] > b["check"]["traffic_ratio"]
    assert all(m["clearance"] > 0 for m in metrics)
