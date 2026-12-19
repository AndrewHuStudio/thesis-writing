"""Real geometry regressions, including negative reviews without relying on stored results."""

from collections import Counter
from copy import deepcopy

import pytest
import shapely as sh

from experiments.layout12.commissions import questions
from experiments.layout16.batch import bare
from tools.layout16.analyst import program
from tools.layout16.generate import generate
from tools.layout16.review import examine, frozen
from tools.layout16.topology import organize


@pytest.fixture(scope="module")
def campus():
    result = generate(questions()["Campus"], "cross")
    assert result["ok"], result["issues"]
    return result


def test_unequal_unit_fronts_and_controlled_transfers(campus):
    p = campus["plan"]
    rooms = {r["id"]: r for r in p["rooms"]}
    uses = {r.get("use"): r for r in p["rooms"]}
    assert uses["ct"]["via"] == "diagnostic"
    assert uses["admissions"]["via"] == "transfer:door"
    assert uses["rescue"]["via"] == "urgent:door"
    assert uses["biochem"]["via"] == "lab:back"
    assert uses["specimen"]["via"] == "sample:wait"
    assert uses["dispensing"]["via"] == "drugrail"
    assert uses["rescue"]["net"] > uses["urgent_exam"]["net"] > uses["weak_current"]["net"]
    assert {f["device"] for f in p["furniture"] if "device" in f} >= {"ct", "dr", "mr"}
    assert any(d["id"] == "X-specimen" and d["kind"] == "window" for d in p["doors"])
    assert (
        Counter(r["group"] for r in rooms.values() if r["kind"] == "consultation")
        == campus["case"]["vertical"]["1"]
    )
    assert campus["clearance"]["square_post_hits"] == 0
    assert not campus["clearance"]["indoor_near"]


def test_paths_respect_roles_and_floors(campus):
    j = campus["review"]["journeys"]
    routes = j["routes"]
    roles = {"emergency", "inpatient", "staff", "logistics", "waste", "patient"}
    assert roles <= routes.keys()
    rows = {r["id"]: r for r in campus["plan"]["rooms"]}
    uses = lambda t: [rows[k].get("use") for k in t["stops"] if k in rows]
    assert uses(routes["emergency"][0]) == ["urg_triage", "rescue", "ct", "observe"]
    assert uses(routes["inpatient"][0]) == ["admissions", "bed_stage", "bed_lift"]
    assert uses(routes["upper"][0]) == ["registration", "lift"]
    assert all(
        uses(t)[0] in ("booking", "registration") and uses(t)[-1] == "counter" for t in routes["patient"]
    )
    assert len(j["coverage"]) == 24 and j["summary"]["waste"]["through_public"] == 0
    assert not j["contacts"]["patient-waste"]["pairs"]
    assert j["summary"]["patient"]["mean_m"] < j["summary"]["main_counter"]["mean_m"]
    assert not any("urgent:route" in t["rooms"] for t in routes["patient"])


def test_windows_clear_posts_and_portals(campus):
    p = campus["plan"]
    walls = {w["id"]: w for w in p["walls"]}
    blocked = sh.union_all(
        [sh.box(*c["box"]) for c in p["grid"]["columns"]] + [sh.LineString(d["segment"]) for d in p["doors"]]
    )
    assert len(p["windows"]) > 10
    for w in p["windows"]:
        segment = sh.LineString(w["segment"])
        wall = walls[w["wall"]]
        assert wall["kind"] == "exterior"
        assert sh.LineString(wall["axis"]).buffer(1e-6).covers(segment)
        assert segment.disjoint(blocked)


def test_reject_changed_assignments(campus):
    c = program(questions()["Campus"])
    altered = deepcopy(campus["case"])
    altered["vertical"]["2"].clear()
    altered["project"]["layout_site"]["entrance_anchors"][-1]["point"] = [0, 0]
    errors = frozen(c, altered, campus["organization"])
    assert "changed:vertical" in errors and any(e.startswith("changed:entrance") for e in errors)
    with pytest.raises(ValueError):
        examine(campus | {"clearance": {}})


def test_conditional_emergency_and_mobility():
    q = questions()["Campus"]
    c = program(q | {"positioning": "ambulatory", "weights": {"皮肤科": 6}})
    assert "皮肤科" in c["vertical"]["1"] and not c["acute"]
    assert not any(t["use"] == "rescue" for t in c["schedule"])
    with pytest.raises(ValueError):
        organize(c, "unknown")
    with pytest.raises(ValueError):
        program(q | {"ground_required": ["不存在"]})


def test_no_brief_means_infer_without_fabricated_site_access():
    request = bare("Medium")
    result = generate(request)
    assert result["ok"], result["issues"]
    assert result["case"]["inferred"] and result["case"]["inpatient"]
    doors = result["plan"]["project"]["layout_site"]["entrance_anchors"]
    assert {tuple(a["point"]) for a in doors} == {tuple(request["entrance_anchors"][0])}
    assert "shared_site_access" in result["review"]["warnings"]
