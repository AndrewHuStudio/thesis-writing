"""Design properties across the research commission and physical plan interfaces."""

from copy import deepcopy

import pytest

from tools.layout12.program import develop


def request():
    def region(coords):
        return {"polygon": {"exterior": coords, "holes": []}}

    site = {
        "units": "m",
        "boundary": region([[0, 0], [96, 0], [96, 90], [0, 90]]),
        "buildable_areas": [region([[5, 5], [91, 5], [91, 85], [5, 85]])],
        "entrance_anchors": [
            {"id": "street", "point": [48, 0], "role": "patient", "primary": True},
            {"id": "team", "point": [96, 74], "role": "staff"},
        ],
    }
    return {
        "project": {"layout_site": site, "fixed_objects": []},
        "departments": {"内科": 6, "眼科": 5},
        "imaging": True,
        "floors": 3,
        "id": "test",
    }


def test_open_and_detailed_design_rights():
    case = develop(request(), use_priors=False)
    by_kind = {v["kind"]: v for v in case["schedule"]}
    assert by_kind["imaging"]["area"] > by_kind["consultation"]["area"] > by_kind["toilet"]["area"]
    assert by_kind["registration"]["group"] != by_kind["consultation"]["group"]
    assert all(v["min_area"] <= v["area"] <= v["max_area"] for v in case["schedule"])
    altered = deepcopy(case)
    altered["schedule"][0].update(area=59, min_area=59, max_area=59)
    assert develop(altered, use_priors=False)["schedule"] == altered["schedule"]
    assert by_kind["hall"]["minimum_seats"] > 0


def test_hub_is_programmed_before_openings():
    from tools.layout12.compose import compose

    case = develop(request(), use_priors=False)
    rooms = compose(case, "forum", 0)
    by_id = {v["id"]: v for v in rooms}
    assert by_id["lobby"]["kind"] == "lobby"
    assert by_id["lobby"]["target"] >= case["project"]["lobby_min"]
    assert all(r["via"] == "lobby" for r in rooms if r["kind"] in {"pharmacy_counter", "registration"})
    assert all(by_id[r["via"]]["kind"] == "hall" for r in rooms if r["kind"] == "triage")
    assert len([r for r in rooms if r.get("zone") == "back"]) >= 2


def test_published_geometry_matches_usable_entrances():
    from tools.layout12.generate import explore
    from tools.layout12.review import audit

    case = develop(request())
    study = explore(case, forms=["forum"], limit=1)
    assert study["plans"], study["journal"]
    p = study["plans"][0]
    report = audit(case, p)
    assert report["ok"], report["issues"]
    assert report["entries"]["street"]["kind"] in {"lobby", "vestibule"}
    assert report["entries"]["team"]["first"] != report["entries"]["street"]["first"]
    assert len(report["routes"]["patient"]) == 11
    assert any(f["kind"] == "information" for f in p["furniture"])
    assert {d["spaces"][1] for d in p["doors"] if d["kind"] == "window" and d["role"] == "patient"} == {
        "lobby"
    }


def test_waiting_head_is_wider_than_its_clinical_branch():
    from tools.layout12.compose import compose

    case = develop(request())
    rooms = compose(case, "pocket", 0)
    head = next(r for r in rooms if r.get("arrangement") == "pocket")
    stem = next(r for r in rooms if r["id"] == head["unit"] + "-branch")
    width = lambda r: r["box"][2] - r["box"][0]
    assert width(head) > width(stem) + 1.0
    assert any(r["kind"] == "triage" and r.get("via") == head["id"] for r in rooms)


def test_model_cannot_waive_separation_and_fitting_respects_support_minimum():
    from experiments.layout12.commissions import request as commission
    from tools.layout12.generate import explore
    from tools.layout12.review import audit

    c = develop(commission("bounded", access="staff"))
    studies = explore(c, forms=["pocket"], limit=1, tries=1)
    assert studies["plans"], studies["journal"]
    p = studies["plans"][0]
    clinic = next(r for r in p["rooms"] if r["kind"] == "consultation")
    pair = [clinic["id"], clinic["via"]]
    conflict = dict(c, separate=[pair], prediction={"pairs": [{"a": pair[0], "b": pair[1], "score": 100}]})
    review = audit(conflict, p)
    assert not review["ok"] and not review["routes"]
    assert "forbidden_access:" + "/".join(pair) in review["issues"]


def test_local_room_authority_and_physical_recheck():
    from tools.layout12.generate import explore
    from tools.layout12.local import revise

    c = develop(request())
    p = explore(c, forms=["gallery"], limit=1)["plans"][0]
    row = next(s for s in c["schedule"] if s["kind"] == "storage")
    with pytest.raises(ValueError, match="interval"):
        revise(c, p, row["key"], 500)
    child = revise(c, p, row["key"], row["area"] + 1)
    assert child["plan"] and child["plan"]["parent"] == p["digest"]
    comparison = zip(p["rooms"], child["plan"]["rooms"], strict=True)
    assert [r["id"] for r, q in comparison if r["box"] != q["box"]] == ["brief:" + row["key"] + ":1"]
