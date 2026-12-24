"""Shared walls, user permissions and versioned pre-publication experiments."""

from copy import deepcopy

from layout_engine.boundaries import enclosure


def test_deep_open_recess_detected_beyond_throat_scale_and_arrivals_protected():
    plan = {"boxes": {"east": [9, 0, 12, 17], "west": [0, 0, 6, 17], "north": [0, 17, 12, 20]}}
    assert enclosure(plan)["unassigned_m2"] == 51
    plan["doors"] = [{"kind": "entry", "point": [8, 17]}]
    assert enclosure(plan)["unassigned_m2"] == 0
    del plan["doors"]
    plan["court"] = [6, 0, 9, 17]
    assert enclosure(plan)["unassigned_m2"] == 0


def test_continuous_front_reopens_in_study_tool_without_replacing_the_whole_floor():
    from jsonschema import Draft202012Validator

    from tools.draft import COORDINATE

    validator = Draft202012Validator(COORDINATE)
    assert validator.is_valid({"mode": "coordinate", "from_study": 2, "candidate": 1})
    assert not validator.is_valid({"mode": "coordinate", "from_study": 2})
    assert not validator.is_valid({"mode": "coordinate", "from_study": 2, "candidate": 0})


def test_throat_and_hidden_void_have_one_axis_area_and_distinct_wall_area():
    plan = {
        "boxes": {
            "left": [0, 0, 2, 8],
            "base": [2, 0, 10, 2],
            "top": [2, 6, 10, 8],
            "right": [5, 2, 10, 5.8],
        }
    }
    report = enclosure(plan)
    assert report["unassigned_m2"] == 13
    assert report["axis_holes"] == 0
    assert report["wall_cavities_m2"] == [9.8624]
    assert set(report["voids"][0]["spaces"]) == set(plan["boxes"])
    plan["boxes"]["right"][3] = 6
    assert enclosure(plan)["axis_holes"] == 1
    plan["court"] = [2, 2, 5, 6]
    assert enclosure(plan)["unassigned_m2"] == 0
    assert not enclosure(plan)["wall_cavities_m2"]


def test_room_level_repair_locks_remote_space_and_preserves_service_faces():
    from experiments.spatial.sites import project
    from layout_engine.local import reshape

    p = project("S")
    p["rooms"] = {k: {"area": 12, "short": 2.6, "cap": 22} for k in ("a", "b")}
    plan = {
        "boxes": {
            "a": [6, 6, 10, 10],
            "b": [10.4, 6, 14.4, 10],
            "wait": [6, 10, 14.4, 14],
            "remote": [14.4, 10, 19, 14],
        },
        "access": {"a": "wait", "b": "wait"},
        "grid": [[6, 10.2, 14.4], [6, 10, 14]],
        "doors": [],
        "court": [],
        "kinds": {"a": "room", "b": "room", "wait": "public", "remote": "public"},
    }
    fixed = deepcopy(plan)
    boxes = reshape(p, {"centres": []}, plan, {"a", "b"}, [], 1, 4, [])
    assert boxes["a"][2] == boxes["b"][0] == 10.2
    assert boxes["remote"] == plan["boxes"]["remote"]
    assert boxes["a"][3] == boxes["b"][3] == boxes["wait"][1]
    assert plan == fixed


def test_access_intent_limits_actual_links_and_work_permissions():
    from layout_engine.accessibility import connections
    from layout_engine.relations import link_report, work_options
    from tools.spatial_design import compile_units

    intent = compile_units(
        {
            "units": [{"name": "W", "rooms": ["T"], "group": "g", "to": "FOY"}],
            "work_doors": {"T": "FOY"},
            "allow": [],
            "forbid": [["W", "A"]],
            "direct": [],
            "links": [["FOY", "A"]],
        }
    )
    assert intent["secondary"] == ["T"]
    plan = {
        "boxes": {"T": [0, 0, 3, 4], "$hall": [3, 0, 7, 4], "W": [0, 4, 4, 8], "A": [4, 4, 7, 8]},
        "access": {"T": "W"},
        "kinds": {"T": "room", "W": "public", "$hall": "public", "A": "public"},
        "doors": [{"a": a, "b": b, "kind": "open"} for a, b in [("W", "$hall"), ("$hall", "A"), ("A", "W")]],
    }
    assert "FOY" in work_options(plan)["T"]
    report = link_report(intent, plan)
    assert report["forbidden"] == [["A", "W"]]
    assert report["missing"] == [["FOY", "T"]]
    plan["doors"][-1] = {"a": "T", "b": "$hall", "kind": "staff"}
    assert not link_report(intent, plan)["missing"]
    assert connections(plan, True).has_edge("T", "$hall")
    assert not connections(plan, False).has_edge("T", "$hall")


def test_budget_expiry_does_not_declare_infeasibility():
    from layout_engine.local import outcome

    assert "unknown" in outcome("UNKNOWN")
    assert "infeasible" in outcome("INFEASIBLE")


def test_work_metrics_count_route_pairs_and_intersections_separately():
    from layout_engine.coordination import movements

    routes = [
        {"id": k, "role": role, "points": pts, "cells": [], "stops": []}
        for k, role, pts in [
            ("A", "waste", [[0, 0], [5, 0]]),
            ("B", "logistics", [[2, 0], [5, 0]]),
            ("C", "logistics", [[0, 0], [4, 0]]),
            ("P", "patient", [[1, -1], [1, 1], [2, 1], [2, -1]]),
        ]
    ]
    m = movements({}, routes)
    assert m["shared_pairs"] == 2
    assert m["shared_unique_m"] == 5
    assert m["waste_patient_points"] == 2
    assert m["waste_patient_pairs"] == 1


def test_paired_proposal_protects_parent_and_rejects_false_work_door():
    import pytest

    from core.tools import ToolError
    from experiments.spatial.probe import CONTROL, concept
    from experiments.spatial.sites import project
    from layout_engine.coordination import readback, revise
    from layout_engine.study import study
    from tools.draft import draft_trials, proposal
    from tools.group_brief import STUDY

    p = project("S")
    o = concept(p, True)
    t = study(p, o, [CONTROL])[0]
    assert not t["errors"]
    readback(p, o, t)
    source = {"intent": o, "trials": [t], "base": 0, "sources": {"project": 1}}

    def read(keys):
        return {k: (0, None) if k == "floor_layout" else (1, source) for k in keys}

    patch = {
        "from_study": 1,
        "candidate": 1,
        "work_doors": {},
        "allow": t["proof"]["links"]["additional"],
        "forbid": [],
        "entries": o["entries"],
        "staff_at": o["staff_at"],
        "waste_at": o["waste_at"],
        "permit_restore": True,
    }
    with pytest.raises(ToolError):
        proposal(p, patch | {"from_study": 2}, read)
    altered, base = proposal(p, patch, read)
    assert base["trial"]["plan"] == t["plan"]
    assert "allow" not in o
    control = {"mode": "access"}
    rows = draft_trials(p, {"intent": altered, "reference": base}, [control])
    assert rows[-1]["rollback"] and rows[-1]["plan"] == t["plan"]
    with pytest.raises(ToolError):
        proposal(p, patch, lambda keys: {k: (1, source if k == STUDY else {}) for k in keys})
    bad = deepcopy(altered)
    bad["work_doors"] = {"T1": "W1"}
    assert revise(p, bad, t, control)["errors"]


def test_equal_envelopes_with_different_room_faces_survive_reduction():
    from layout_engine.fronts import distinct

    first = (6, 8, {"h": (0, 4, 6, 8), "a": (0, 0, 3, 4), "b": (3, 0, 6, 4)})
    second = (6, 8, {"h": (0, 4, 6, 8), "a": (3, 0, 6, 4), "b": (0, 0, 3, 4)})
    assert distinct([first, first, second]) == [first, second]


def test_experiment_compares_first_trial_before_publication_only():
    import pytest

    from core.tools import ToolError
    from tools.group_brief import STUDY
    from tools.group_design import select

    def read(keys):
        return (
            {STUDY: (1, {"sources": {}, "engine": "independent", "paired": True, "round": 1})}
            if STUDY in keys
            else {}
        )

    with pytest.raises(ToolError, match="first observed"):
        select({"study_revision": 1}, read)


def test_work_diagnosis_only_lists_stops_without_an_alternate_port():
    from tools.draft import unserved

    t = {
        "plan": {"access": {"a": "W", "b": "W"}, "doors": [{"a": "a", "b": "corridor", "kind": "staff"}]},
        "proof": {
            "movement": {"through_wait": {"task": ["W"]}},
            "opportunities": {"a": ["corridor"], "b": ["other"]},
        },
    }
    p = {"trips": [{"id": "task", "stops": ["@", "a", "b", "@"]}]}
    assert unserved(p, t) == {"b": {"waiting": "W", "tasks": ["task"], "faces": ["other"]}}


def test_relabelled_entry_is_not_a_repaired_first_arrival():
    from tools.draft import arrivals_delta

    before = {"waste": {"target": "staff", "space": "waiting"}, "staff": {"target": "x", "space": "y"}}
    after = {"waste": {"target": "waiting", "space": "waiting"}, "staff": {"target": "x", "space": "x"}}
    assert arrivals_delta(before, after) == {
        "repaired": ["staff"],
        "retargeted": ["waste"],
        "removed": [],
        "added": [],
    }


def test_layout_may_reopen_only_its_current_unpublished_geometry():
    import pytest

    from core.tools import ToolError
    from tools.draft import current_trial
    from tools.group_brief import ORG, STUDY

    sources = {ORG: 2}
    good = {"errors": [], "metrics": {"plan_id": "parent"}}
    source = {"sources": sources, "base": 0, "trials": [good, {"errors": ["rejected"]}]}

    def read(keys):
        return {STUDY: (4, source)}

    control = {"from_study": 4, "candidate": 1}
    assert current_trial(read, sources, control) == good
    for c in [control | {"from_study": 3}, control | {"candidate": 2}]:
        with pytest.raises(ToolError):
            current_trial(read, sources, c)
    with pytest.raises(ToolError):
        current_trial(read, {ORG: 3}, control)


def test_rollback_compares_actual_intermediate_doors_and_not_just_root_intent():
    from tools.draft import comparison_table

    def sample(gates, links, mean, n):
        return {
            "errors": [],
            "plan": {"entries": {k: {"target": k, "space": k} for k in gates}},
            "usage": {"journeys": {"patient": {"mean": mean}}},
            "split_comparison": {},
            "proof": {
                "movement": {"through_wait": {}, "shared_pairs": 2, "waste_patient_pairs": n},
                "links": {"additional": links, "work": []},
                "boundary": {"unassigned_m2": 0},
            },
        }

    root = sample(["main", "split:a"], [["X", "Y"]], 100, 0)
    kept = sample(["main"], [["X", "Y"]], 90, 0) | {"retained": [2, 1], "rollback": True}
    new = sample(["main"], [], 115, 2)
    rows = comparison_table({"trials": [new, kept]}, {"trial": kept, "original": root})
    assert rows["2"]["actual_entries"] == ["main"]
    assert rows["2"]["additional"] == [["X", "Y"]]
    assert rows["1"]["additional"] == []
    assert rows["1"]["delta_vs_start"]["patient_m"] == 15
    assert rows["2"]["delta_vs_start"]["patient_m"] == -10
    assert rows["1"]["delta_vs_start"]["waste_patient_pairs"] == 2
    assert rows["2"]["restored_from"] == [2, 1]
