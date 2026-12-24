"""Frozen projects remain immutable while derived conditions reach the built plan."""

from experiments.campus.run import frozen
from layout_engine.validation import fingerprint
from tools.clinical import conditions


def test_typed_conditions_keep_commission():
    p = frozen("L")
    digest = fingerprint(p)
    profile = conditions(p, [], "daylight")
    assert fingerprint(p) == digest == profile["project"]
    rooms = profile["rooms"]
    assert rooms.keys() == p["rooms"].keys()
    assert rooms["B02"]["kind"] == "consultation"
    assert rooms["B01"]["kind"] == "hall"
    assert rooms["G02"]["kind"] == "imaging"
    assert rooms["J02"]["kind"] == "pharmacy_counter"
    assert rooms["B02"]["aspect"] != rooms["B01"]["aspect"]
    assert profile["evidence"]["consultation"]["rooms"] == 274


def test_doctors_and_waiting_use_different_depths():
    from layout_engine.weave import options

    p = frozen("L")
    p["care"] = conditions(p, [], "capacity")
    c = dict(depth=8, branch=3, street=4, hub=6, pitch=8, spacing=1)
    variants = options(p, dict(load="both", parts=[["B"], "@main"]), c)
    assert any(isinstance(d, tuple) and min(d) <= 68 and max(d) >= 78 for d, _, _ in variants)


def test_work_interfaces_and_real_routes():
    from layout_engine.weave import detail
    from layout_engine.validation import measure
    from layout_engine.journeys import journeys
    from layout_engine.accessibility import connectivity
    from test_weave import concept, intent
    from tools.clinical import interfaces

    p = frozen("M")
    o = intent(p, concept(p, [0, 8, 0, 0, 0]))
    spec = conditions(p, [], "capacity")
    links = [
        dict(a=a, b=b, mode=m)
        for a, b, m in [("J02", "J03", "work"), ("J03", "J04", "supply"), ("G02", "G03", "return")]
    ]
    o.update(interfaces(p, spec, links, ["J02"]))
    c = dict(depth=6.4, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1)
    f = detail(p, o, c)
    assert not measure(p, o, f)["errors"]
    assert not connectivity(p, o, f)
    assert f["access"]["G02"].startswith("$bay")
    assert f["access"]["G02"] == f["access"]["G03"]
    from tools.unit_study import diagnostics

    trips = fingerprint(p["trips"])
    report = diagnostics(p, o, f, measure(p, o, f)["clear"])
    assert report["staff_walk_m"]["G02-G03"] > 0 and not report["staff_walk_errors"]
    assert fingerprint(p["trips"]) == trips
    assert {d["kind"] for d in f["doors"] if d["a"] == "J02"} >= {"staff", "window"}

    def task(role, a, b):
        t = dict(role=role, id="walk", gate="main", stops=[a, b])
        req = dict(p, trips=[t])
        paths, errors = journeys(req, o, f)
        assert bool(errors) == bool(connectivity(req, o, f))
        return None if errors else [f["doors"][i]["kind"] for i in paths[0]["doors"]]

    assert task("staff", "J02", "J03") == ["direct"]
    assert task("logistics", "J03", "J04") == ["direct"]
    assert task("waste", "J03", "J04") is None
    assert task("patient", "J02", "J03") is None
    assert task("patient", "B02", "J02")[-1] == "window"
    f["doors"] = [d for d in f["doors"] if d["kind"] != "direct"]
    assert any("missing direct" in e for e in measure(p, o, f)["errors"])


def test_facade_cost_and_interior_void_protection():
    from layout_engine.weave import detail
    from layout_engine.validation import measure
    from test_weave import concept, intent

    p = frozen("M")
    o = intent(p, concept(p, [0, 8, 0, 0, 0]))
    o["care"] = conditions(p, [], "flow") | dict(align="both", links=[], windows=[])
    f = detail(p, o, dict(depth=6.2, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1))
    assert len(f["courts"]) == 1
    assert not measure(p, o, f)["errors"]
    log = f["solver"]
    assert log["terms"]["rooms"] > 0 and "wall" in log["terms"] and "grid" in log["terms"]
    assert sum(log["terms"].values()) == log["objective"]


def test_restore_requires_new_generation_and_same_brief():
    from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR
    from tools.weave import draft
    from tools.weave import arrange
    from tools.group_design import select
    from test_weave import concept
    from tools.campus import gate_services
    from core.tools import ToolError
    import pytest

    p = frozen("S")
    b = dict(engine="independent", sources={PROJECT: 1}, problem=p, clinical=conditions(p, [], "flow"))
    data = {PROJECT: (1, p), BRIEF: (1, b), STUDY: (0, None), FLOOR: (0, None)}

    def read(keys):
        return {k: data[k] for k in keys}

    a = concept(p, [0, 0]) | dict(
        brief_revision=1,
        decision="flow",
        restore=0,
        links=[],
        windows=[],
        align="both",
        centre_waiting=True,
        to={k: v[0] for k, v in gate_services(p).items() if k != "main"},
    )
    c = dict(depth=4.8, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1)
    for rev, axis in enumerate([50, 60], 1):
        data[ORG] = (rev, arrange(a | dict(lobby=axis), read))
        data[STUDY] = (rev, draft(dict(controls=[c], organization_revision=rev, decision="trial"), read))
    history = data[STUDY][1]["history"]
    assert history[0]["organization"] == 1 and history[0]["trials"][0]["geometry"]
    assert "plan" not in history[0]["trials"][0]
    data[ORG] = (3, arrange(a | dict(restore=1), read))
    assert data[ORG][1]["intent"] == history[0]["intent"]
    choice = dict(study_revision=2, candidate=1, expected_revision=0, decision="ok")
    with pytest.raises(ToolError):
        select(choice, read)
    data[STUDY] = (3, draft(dict(controls=[c], organization_revision=3, decision="verify"), read))
    assert select(choice | dict(study_revision=3), read)["delivery"]["study_revision"] == 3
    data[BRIEF] = (2, b)
    with pytest.raises(ToolError):
        arrange(a | dict(restore=1, brief_revision=2), read)


def test_data_driven_control_limits_and_access():
    from layout_engine.units import unit

    p = frozen("S")
    care = conditions(p, [], "capacity") | dict(windows=["J01"])
    p["care"] = care
    _, _, (_, bounds, _, _) = unit(p, ["J", "G"], (54, 56), "both")
    assert bounds["J01"][0] >= 34


def test_generic_public_service_cannot_turn_into_a_window():
    import pytest
    from tools.clinical import interfaces
    from core.tools import ToolError

    p = frozen("L")
    profile = conditions(p, [], "flow")
    with pytest.raises(ToolError, match="窗口"):
        interfaces(p, profile, [], ["A06"])


def test_patient_link_cannot_override_staff_only_room():
    import pytest
    from core.tools import ToolError
    from tools.clinical import interfaces

    p = frozen("M")
    profile = conditions(p, [], "flow")
    with pytest.raises(ToolError, match="非公众"):
        interfaces(p, profile, [dict(a="J02", b="J03", mode="patient")], [])


def test_public_room_can_keep_corridor_and_main_hall_doors():
    from layout_engine.weave import detail
    from layout_engine.validation import measure
    from test_weave import concept, intent

    p = frozen("S")
    o = intent(p, concept(p, [0, 0]))
    o["care"] = conditions(p, [], "flow") | dict(align="both", links=[], windows=[], lobby_doors=["B01"])
    plan = detail(p, o, dict(depth=4.8, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1))
    assert not measure(p, o, plan)["errors"]
    assert {d["b"] for d in plan["doors"] if d["a"] == "B01"} == {"$hall", plan["access"]["B01"]}
    plan["doors"] = [d for d in plan["doors"] if (d["a"], d["b"]) != ("B01", "$hall")]
    assert any("missing public B01 $hall" in e for e in measure(p, o, plan)["errors"])


def test_target_area_changes_geometry_and_long_depth_is_penalized():
    from layout_engine.units import unit, quality

    p = frozen("M")
    p["care"] = conditions(p, [], "capacity")
    room = p["rooms"]["B02"]
    spec = p["care"]["rooms"]["B02"]
    assert quality(room, spec, 35, 86, "flow") == quality(room, spec, 86, 35, "flow")
    assert quality(room, spec, 35, 86, "flow") > quality(room, spec, 44, 52, "flow")

    def frontage():
        return unit(p, ["B"], (60, 60), "front")[2][1]["B02"][0]

    width = frontage()
    p["rooms"]["B02"] = dict(room, area=room["area"] + 4)
    assert frontage() > width
