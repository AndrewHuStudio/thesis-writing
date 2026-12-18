"""Behavioural checks on catchment planning, delivered geometry and change isolation."""

from copy import deepcopy
from collections import Counter

import pytest
from core.tools import ToolError
from experiments.layout07_cases import commission


def test_service_ids_outweigh_administrative_grouping():
    from tools.layout07.districts import divide

    case = commission()
    p, brief = case["project"], case["brief"]
    for row in brief["rooms"]:
        row["group_id"] = "A"
    brief["groups"] = brief["groups"][:1]
    old = deepcopy(case)
    zones = divide(p, brief, "shared")
    assert [set(r.node for r in z.members if r.kind == "consultation") for z in zones.pods] == [
        {"clinicA", "frontA"},
        {"clinicB", "frontB"},
        {"clinicC", "frontC"},
    ]
    assert {r.kind for r in zones.plaza} == {"registration", "pharmacy", "pharmacy_counter"}
    assert Counter(r.node for r in zones.rooms) == {r["id"]: r["count"]["value"] for r in brief["rooms"]}
    assert case == old
    p["waiting_units"][1]["serves"].append("clinicC")
    with pytest.raises(ToolError):
        divide(p, brief, "shared")


def test_new_engine_respects_ward_access_and_does_not_lose_rooms():
    from tools.layout07 import explore

    case = commission()
    project = case["project"]
    project["joint_program"].update(engine="district", mandatory_halls=["brief:waitA:1"])
    state = {"project": (1, project), "design_brief": (1, case["brief"])}
    result = explore(
        dict(project_revision=1, brief_revision=1, decision="候诊与后勤"),
        lambda keys: {k: state[k] for k in keys},
    )
    assert any(
        m["instances"] > 60
        and m["through"] >= 7
        and m["equipment_failed"] == 0
        and m["fit"] == 19
        and m["extended"]["complete"] == 19
        for m in result["comparison"]
    )


def test_staff_and_logistics_cannot_supply_a_patient_shortcut():
    from experiments.layout07bf.cases import job
    from tools.layout07 import explore

    case = job("T")
    project = case["project"]
    project["joint_program"]["mandatory_halls"] = ["brief:waitC:1"]
    state = {"project": (1, project), "design_brief": (1, case["brief"])}
    result = explore(
        dict(project_revision=1, brief_revision=1, decision="入口分权"),
        lambda keys: {k: state[k] for k in keys},
    )
    assert result["comparison"]
    assert all(
        m["unusable_holes"] == 0 and m["logistics"]["shared_patient_doors"] == 0 and m["through"] >= 9
        for m in result["comparison"]
    )
    assert any(m["nurses_at_hall"] == 3 and m["courts"] >= 2 for m in result["comparison"])
    assert any(a.get("feedback") and a["status"] == "eligible" for a in result["journal"]["attempts"])
    assert any(m["staff"]["via_wait"] == 0 and m["nurses_at_hall"] == 3 for m in result["comparison"])
    for option in result["alternatives"]:
        assignments = {r["id"]: r for r in option["patch"]["entrance_assignments"]}
        assert assignments["patients"]["entrance_node_ids"] == ["lobby"]
        assert "returnway" not in assignments["patients"]["transit_node_ids"]
        assert assignments["logistics"]["transit_node_ids"] == ["returnway"]


def test_unspecified_service_is_designed_and_rechecked_from_pinned_inputs(tmp_path):
    from experiments.layout07bf.cases import job
    from experiments.layout07_live import start
    from experiments.layout05_scale import call
    from tools.layout07 import EXPLORE, OPTIONS, ADOPT, REALIZE
    from tools.spatial_topology import SPATIAL_TOPOLOGY
    from tools.layout_tools import STUDY, PUBLISH, FLOOR_LAYOUT, verify_current

    data = job("D")
    p = data["project"]
    p["joint_program"]["hall_minima"] = {u["hall"]: u["minimum_seats"] for u in p.pop("waiting_units")}
    store = start(tmp_path / "real", data)
    log = []
    free = dict(expected_revision=0, decision="按席位与科室重新组织")
    call(store, EXPLORE, OPTIONS, dict(**free, project_revision=1, brief_revision=1), log)
    pick = dict(**free, options_revision=1, brief_revision=1, candidate=1)
    call(store, ADOPT, SPATIAL_TOPOLOGY, pick, log)
    call(store, REALIZE, STUDY, dict(**pick, project_revision=1, topology_revision=1), log)
    call(store, PUBLISH, FLOOR_LAYOUT, dict(**free, study_revision=1, candidate=1), log)
    assert verify_current(store, {"revision": 1})["service"]["complete"] == 15
    rows = store.read(["layout_study"])["layout_study"][1]["alternatives"][0]["details"]["service"][
        "records"
    ]
    assert {r["start"] for r in rows} == {"topology:lobby:1"}
    assert all(r["hall"].split(":")[1][-1] == r["clinic"].split(":")[1][-1] for r in rows)
    assert store.read(["project"])["project"][1] == p


def test_one_consultation_extension_reissues_verified_floor(tmp_path):
    from experiments.layout07bf.revision import exercise

    proof = exercise(tmp_path / "change", "S", 1)
    assert proof["added"] == ["brief:clinicA:6"]
    assert proof["prior_floor_stale"] and proof["replacement"]["service"]["complete"] == 8
    assert proof["moved_rooms"] == [] and proof["lost_openings"] == 0
    assert proof["replacement"]["eligible"]


def test_unverified_functions_are_not_relabelled_as_valid():
    from experiments.layout07bf.cases import job
    from tools.layout07 import explore

    case = job("S")
    project = case["project"]
    args = dict(project_revision=1, brief_revision=1, decision="核查受阻条件")
    state = {"project": (1, project), "design_brief": (1, case["brief"])}

    def read(keys):
        return {k: state[k] for k in keys}

    project["joint_program"]["hall_minima"] = {"brief:waitA:1": 6}
    with pytest.raises(ToolError, match="explicit waiting"):
        explore(args, read)
    project["joint_program"].pop("hall_minima")
    project["layout_interfaces"][0]["to_id"] = "brief:clinicA:1"
    result = explore(args, read)
    assert not result["comparison"]
    assert any(
        "unverified_interface" in str(r["issues"]) for r in result["journal"]["attempts"] if "issues" in r
    )
