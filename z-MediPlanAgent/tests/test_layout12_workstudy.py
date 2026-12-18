"""The separate staffing study must never open public access through working rooms."""

from experiments.layout12.commissions import questions
from experiments.layout12.workstudy import variant
from tools.layout12.generate import explore
from tools.layout12.program import develop


def test_staff_study_retains_all_room_bounds_and_does_not_export_to_main():
    c = develop(questions()["Base"])
    p = explore(c, forms=["gallery"], tries=1)["plans"][0]
    candidate, report = variant(c, p, "wing")
    assert report["ok"], report["issues"][:2]
    assert p["digest"] == candidate["parent"]
    assert len(p["rooms"]) < len(candidate["rooms"])
    assert {r["id"]: r["box"] for r in p["rooms"]}.items() <= {
        r["id"]: r["box"] for r in candidate["rooms"]
    }.items()
    assert report["metrics"]["staff_wait"] < p["metrics"]["staff_wait"]
    assert report["metrics"]["traffic_share"] > p["metrics"]["traffic_share"]
    for r in report["routes"]["patient"]:
        assert all(not k.startswith("work-wing") for k in r["rooms"])


def test_transfer_is_not_a_public_shortcut():
    from copy import deepcopy

    from experiments.layout12.returns import explore as test_return

    case = develop(questions()["Special"])
    base = explore(case, forms=["street"], tries=1)["plans"][0]
    original = deepcopy(case)
    trial = test_return(case, base, transfer=True, align=True)
    check = trial["report"]
    assert check["ok"], check["issues"][:3]
    assert case == original
    assert base["metrics"]["clean_soiled_overlap_m"] > 0
    assert check["metrics"]["clean_soiled_overlap_m"] == 0
    assert check["metrics"]["clean_soiled_spaces"] == []
    assert check["metrics"]["traffic_share"] > base["metrics"]["traffic_share"]
    assert check["metrics"]["patient_m"] == base["metrics"]["patient_m"]
    assert all("return-" not in room for t in check["routes"]["patient"] for room in t["rooms"])
    hatches = [d for d in trial["plan"]["doors"] if d["id"].startswith("transfer-")]
    assert len(hatches) == 4 and all(d["kind"] == "window" and d["clear_width"] == 0 for d in hatches)
