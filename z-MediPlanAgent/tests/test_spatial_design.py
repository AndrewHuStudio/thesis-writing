"""Joint geometry, frozen programme, actual portals and isolation of prediction."""

from copy import deepcopy
from statistics import mean

import pytest
from experiments.spatial.probe import concept, CONTROL
from experiments.spatial.sites import project
from layout_engine.packing import Conflict
from layout_engine.site import domain
from layout_engine.skeleton import check_program
from layout_engine.study import study
from layout_engine.use import inspect
from layout_engine.validation import measure
from tools.spatial_design import compile_units
from tools.spatial_advice import audit


def test_same_experiment_dimensions_and_distinct_service_demands():
    for size, area, count in [("S", 660, 3), ("M", 2520, 13), ("L", 6720, 36)]:
        p = project(size)
        assert domain(p).area == area
        assert len([t for t in p["trips"] if t["role"] == "patient"]) == count
        assert set(p["seats"]) == set(p["scale"])
    assert "CT" not in project("M")["rooms"] and "CT" in project("L")["rooms"]


def test_network_must_be_connected_and_respect_roles():
    p = project("S")
    o = concept(p, True)
    with pytest.raises(Conflict, match="public nodes"):
        check_program(p, o | dict(links=[]))
    with pytest.raises(Conflict, match="approach"):
        check_program(p, o | dict(main="D"))
    restricted = deepcopy(o)
    restricted["centres"][1]["use"] = "work"
    with pytest.raises(Conflict, match="restricted branch"):
        check_program(p, restricted)


def test_access_inference_never_creates_a_door():
    intent = compile_units(dict(units=[dict(name="W", rooms=["C"], group="g", to="FOY")]))
    assert intent["attach"] == {"W": "FOY"} and intent["groups"][0]["hubs"][0]["rooms"] == ["C"]
    plan = dict(doors=[dict(a="R", b="W", kind="window")])
    prediction = dict(candidates=[dict(from_id="R", to_id="W", logit=99)])
    assert audit(prediction, dict(reject=[["W", "R"]]), plan) == [
        dict(pair=("R", "W"), decision="reject", realized=False)
    ]


def test_joint_plan_is_verified_from_openings_not_centre_distance():
    p = project("S")
    o = concept(p, True)
    trials = study(p, o, [CONTROL, CONTROL | dict(seed=11, depth=5)])
    good = [t for t in trials if not t["errors"]]
    assert good, [t["errors"] for t in trials]
    plan = good[0]["plan"]
    metrics, routes = inspect(p, o, plan)
    assert not metrics["errors"] and metrics["direct_wait"] == [3, 3]
    assert len(routes) == len(p["trips"])
    for row in routes:
        assert row["outdoor"] > 0 and row["indoor"] > 0
    assert metrics["journey_scope"] == "indoor"
    assert all(set(arrival) == {"first"} for arrival in metrics["arrivals"].values())
    longer = deepcopy(plan)
    for d in longer["doors"]:
        if d["kind"] == "entry":
            d["path"].insert(1, [-500, -500])
    assert inspect(p, o, longer)[0] == metrics
    for role in {r["role"] for r in routes}:
        own = [r["indoor"] for r in routes if r["role"] == role]
        assert metrics["journeys"][role]["mean"] == round(mean(own), 2)
        assert metrics["journeys"][role]["max"] == round(max(own), 2)
    assert not measure(p, o, plan)["errors"]
    larger = deepcopy(o)
    larger["centres"][1]["area"] = 999
    assert "public area below intent STREET" in measure(p, larger, plan)["errors"]
    from layout_engine.use import compare_arrivals

    assert compare_arrivals(p, o, plan, routes) == {}
    changed = deepcopy(routes)
    patient = next(t for t in changed if t["role"] == "patient")
    patient["port"] = "split:clinic"
    patient["outdoor"] += 50
    alternate = compare_arrivals(p, o, plan, changed)["split:clinic"]
    assert alternate["assigned_m"] == alternate["via_main_m"]
    assert o["entries"] == {}
    bad = deepcopy(plan)
    bad["doors"] = [d for d in bad["doors"] if {d["a"], d["b"]} != {"$hall", "STREET"}]
    assert any("lost design link" in e for e in measure(p, o, bad)["errors"])
    bad = deepcopy(plan)
    d = next(d for d in bad["doors"] if d["b"] == "@main")
    d["path"][0] = [0, 0]
    assert "exterior @main" in measure(p, o, bad)["errors"]


def test_refinement_cannot_make_a_room_exceed_its_cap():
    from layout_engine.skeleton import refine_voids

    frame = {"south": [0, 0, 5, 1], "north": [0, 4, 5, 5], "east": [4, 1, 5, 4], "west": [0, 1, 1, 4]}
    rooms = {k: {"cap": 6} for k in frame}
    plan = dict(court=[], boxes=deepcopy(frame))
    assert not refine_voids(dict(rooms=rooms), plan)
    assert plan["boxes"] == frame
    del rooms["east"]
    assert refine_voids(dict(rooms=rooms), plan)
    assert plan["boxes"]["east"] == [1, 1, 5, 4]


def test_preserve_reserved_court():
    from layout_engine.skeleton import refine_voids

    boxes = {"south": [0, 0, 8, 2], "north": [0, 6, 8, 8], "east": [6, 2, 8, 6], "west": [0, 2, 2, 6]}
    plan = dict(court=[2, 2, 6, 6], boxes=deepcopy(boxes))
    assert refine_voids(dict(rooms={}), plan)
    assert plan["boxes"] == boxes


def test_frozen_capacity_cannot_be_changed_to_solve_geometry():
    from core.tools import ToolError
    from tools.group_brief import program

    p = project("S") | dict(spatial=True)
    with pytest.raises(ToolError, match="frozen seats"):
        program(dict(project_revision=1, areas={}, waiting={"全科": 1}), lambda keys: {"project": (1, p)})


def test_adoption_needs_an_actual_planned_relationship():
    from core.tools import ToolError
    from tools.spatial_design import organize
    from tools.group_brief import BRIEF, PROJECT

    p = project("S")
    o = concept(p, True)
    units = [
        dict(group=g["name"], name=h["name"], to=o["attach"][h["name"]], rooms=h["rooms"])
        for g in o["groups"]
        for h in g["hubs"]
    ]
    org = {k: v for k, v in o.items() if k not in ("groups", "attach", "first", "near", "secondary")}
    b = dict(
        engine="independent",
        problem=p,
        sources={PROJECT: 1},
        prediction=dict(candidates=[dict(from_id="Z", to_id="C11", logit=100)]),
    )

    def read(keys):
        return {k: (1, b if k == BRIEF else p) for k in keys}

    with pytest.raises(ToolError, match="adoption needs"):
        organize(
            dict(brief_revision=1, intent=org | dict(units=units, adopt=[["C11", "Z"]], reject=[])), read
        )
