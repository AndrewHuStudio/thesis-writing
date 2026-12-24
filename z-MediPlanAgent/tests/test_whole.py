"""Architectural decisions stay attached to their authors and to actual interfaces."""

from copy import deepcopy

import pytest

from core.tools import ToolError
from experiments.spatial.probe import CONTROL, concept
from experiments.spatial.sites import frozen


def example():
    p = frozen("S")
    o = concept(p, True)
    o["groups"][1]["hubs"][0]["name"] = "FOY"
    del o["attach"]["public"]
    o["integrated"] = ["FOY"]
    o.update(allow=[], forbid=[], work_doors={}, adopt=[], reject=[])
    o["architecture"] = {"max_aspect": 2.5, "directions": {}}
    o["programme"] = {
        "target": 31,
        "ceiling": 50,
        "short": 4.6,
        "ratio": 1.8,
        "front": ["N", "R"],
        "occupants": 12,
        "basis": "test",
    }
    return p, o


def test_central_service_replaces_corridor_and_realizes_windows():
    from layout_engine.skeleton import check_program, solve
    from layout_engine.validation import measure

    p, o = example()
    check_program(p, o)
    plan = solve(p, o, CONTROL, [])
    check = measure(p, o, plan)
    assert not check["errors"]
    assert "FOY" not in plan["boxes"]
    assert p["minimum_lobby"] <= check["clear"]["$hall"] <= 50
    assert any(d["a"] == "R" and d["b"] == "$hall" and d["kind"] == "window" for d in plan["doors"])
    assert plan["access"]["N"] == "$hall"
    x, y, u, v = plan["boxes"]["$hall"]
    assert max(u - x, v - y) <= min(u - x, v - y) * 1.8 + 1e-5


def test_resize_hall_can_release_more_than_six_percent_without_moving_remote():
    from layout_engine.local import reshape

    p, o = example()
    plan = {
        "boxes": {"$hall": [5, 5, 15, 14], "remote": [15, 5, 20, 14]},
        "grid": [[5, 15, 20], [5, 14]],
        "kinds": {"$hall": "public", "remote": "public"},
        "access": {},
        "doors": [],
        "court": [],
    }
    after = reshape(p, o, plan, {"$hall"}, [], 5, 1, [])
    x, y, u, v = after["$hall"]
    assert 16 <= (u - x - 0.2) * (v - y - 0.2) <= 50.001
    assert after["remote"] == plan["boxes"]["remote"]


def test_retargeting_and_deleting_split_are_not_feedback():
    from tools.architect import targets

    _p, o = example()
    o["entries"] = {"全科": "B"}
    for new in [o | {"staff_at": "FOY"}, o | {"entries": {}}, o | {"main": "B"}]:
        with pytest.raises(ToolError):
            targets(o, new)
    targets(o, deepcopy(o))


def test_fixed_program_and_directly_opened_services_are_distinct():
    from jsonschema import Draft202012Validator

    from tools.architect import planning_schema
    from tools.group_brief import PROGRAM

    p, o = example()
    schema = planning_schema(p, PROGRAM.parameters["properties"])
    check = Draft202012Validator(schema)
    valid = {
        "areas": {},
        "waiting": p["seats"],
        "programme": o["programme"],
        "sharing": "shared",
        "decision": "test",
        "predict": True,
        "expected_revision": 0,
        "project_revision": 1,
    }
    check.validate(valid)
    for change in (
        {"predict": False},
        {"waiting": {}},
        {"areas": {"R": 17}},
        {"programme": o["programme"] | {"front": ["C11"]}},
    ):
        assert not check.is_valid(valid | change)


def test_diagnosis_does_not_count_a_work_door_as_a_public_counter():
    from layout_engine.public_space import read_design

    p, o = example()
    boxes = {"$hall": [0, 0, 7, 6], "STREET": [7, 0, 12, 6]}
    plan = {
        "boxes": boxes,
        "doors": [
            {"a": "R", "b": "$hall", "kind": "staff"},
            {"a": "R", "b": "STREET", "kind": "window"},
            {"a": "N", "b": "$hall", "kind": "public"},
        ],
    }
    result = read_design(p, o, plan, {"clear": {"$hall": 39, "STREET": 25}})
    assert result["fronts"]["R"] == ["STREET"]
    assert result["unmet_front"] == ["R"]


def test_fresh_organization_can_merge_public_hub_without_losing_room_ownership():
    from tools.spatial_design import compile_units

    i = {
        "units": [
            {"name": "FOY", "group": "arrival", "to": "FOY", "rooms": ["N", "R"]},
            {"name": "W1", "group": "consult", "to": "FOY", "rooms": ["C1"]},
        ],
        "architecture": {},
    }
    o = compile_units(i)
    assert o["attach"] == {"W1": "FOY"}
    assert o["integrated"] == ["FOY"]
    assert o["groups"][0]["hubs"][0]["rooms"] == ["N", "R"]


def test_four_pairwise_contacting_centres_report_specific_geometric_conflict():
    from itertools import combinations

    from layout_engine.packing import Conflict
    from layout_engine.skeleton import check_program

    p, o = example()
    for k in ("junction", "court_edge"):
        o["centres"].append({"id": k, "area": 10, "title": k, "use": "street"})
    o["links"] = list(combinations((c["id"] for c in o["centres"]), 2))
    with pytest.raises(Conflict, match="pairwise"):
        check_program(p, o)
    o["links"].pop()
    check_program(p, o)


def test_different_optima_and_failed_trials_are_distinct():
    from tools.architect import tradeoffs

    rows = [
        {"failure": ["UNKNOWN"]},
        {"patient_m": 15, "unassigned_m2": 0},
        {"patient_m": 13, "unassigned_m2": 2},
        {"patient_m": 16, "unassigned_m2": 0},
    ]
    assert tradeoffs(rows) == {
        "patient_m": {"minimum": 13, "candidates": ["3"]},
        "unassigned_m2": {"minimum": 0, "candidates": ["2", "4"]},
    }


def test_two_work_arrivals_leave_distinct_frontage():
    from layout_engine.portals import arrival_span

    p, o = example()
    assert o["staff_at"] == o["waste_at"]
    lo, hi = arrival_span(o, "staff", o["staff_at"], 0, 4.2, 1, p)
    assert hi - lo == pytest.approx(2.1)
    assert arrival_span(o, "main", "$hall", 0, 4.2, 1, p) == (0, 4.2)


def test_shared_hall_cannot_spend_the_entrance_facade_twice():
    from layout_engine.packing import Conflict
    from layout_engine.public_space import interface_budget

    p, o = example()
    available = interface_budget(p, o)["available_max_m"]
    o["attach"].update({str(i): "FOY" for i in range(8)})
    with pytest.raises(Conflict, match="usable frontage"):
        interface_budget(p, o)
    o["attach"] = {k: "STREET" for k in o["attach"]}
    assert interface_budget(p, o)["available_max_m"] == available
