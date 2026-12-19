"""Acceptance boundaries for the Layout18 research tools."""

from copy import deepcopy

from experiments.layout17.cases import inputs
from tools.layout17.topology import intent, program


def test_emergency_frontage_accounts_for_walls_without_dropping_observation():
    from tools.layout18.units import assemble

    c = program(inputs()["Base"] | {"acute": True, "imaging": True, "lab": True})
    original = deepcopy(c)
    pods, log = assemble(c, intent(c), 8.4)
    band = [r for r in pods["west"].rows if r.get("sector") == "rescue"]
    assert c == original
    assert {r["use"] for r in band} == {"rescue", "observe"}
    for r in band:
        x, y, u, v = r["box"]
        assert min(u - x, v - y) - 0.16 >= {"rescue": 5.4, "observe": 5.55}[r["use"]]
    assert log["west"]["rejected"]


def test_repartition_protects_the_entrance_and_keeps_clinical_support_on_its_rail():
    from tools.layout18.units import assemble, coordinate

    c = program(inputs()["Medium"])
    g = intent(c)
    pods, _ = assemble(c, g, 8.4)
    before = deepcopy(pods)
    log = coordinate(pods, c, g)
    assert before["entry"] == pods["entry"]
    for group in g["clinical"]:
        rooms = [r for r in pods[group].rows if r.get("sector") == "rear"]
        assert {r["via"] for r in rooms} == {group + ":rail"}
        assert len({r["box"][3] for r in rooms}) == 1
        assert rooms[-1]["use"] == "waste"
        assert log[group]["before_step_m"] > log[group]["after_step_m"]


def test_shorter_walk_cannot_override_waste_or_lost_clearance():
    from tools.layout18.judgment import compare

    first = dict(
        total=180,
        urgent=80,
        staff_wait=4,
        clean_pairs=1,
        waste_public=0,
        blind=7,
        straight=56,
        share=0.44,
        detour=12,
        staff_overlap=22,
        supply=11,
        fissure=1,
        service=27,
    )
    worse = first | {"waste_public": 1, "total": 100}
    assert not compare(first, worse)["adopt"]
    assert not compare(first, None)["adopt"]
    assert compare(first, first | {"total": 155, "staff_wait": 2})["adopt"]


def test_middle_wait_faces_both_halves_and_no_clinic_loses_its_door_wall():
    from tools.layout10.walls import network
    from tools.layout18.geometry import variants
    from tools.layout18.knowledge import apply_priors
    from tools.layout18.units import assemble

    c = apply_priors(program(inputs()["Campus"]))
    g = intent(c)
    pods, _ = assemble(c, g, 8.4)
    parts = variants(pods, c, g, {})
    for group in g["clinical"]:
        middle, log = parts[group]["middle"]
        edges = {frozenset(w["spaces"]) for w in network(middle.rows) if w["length"] >= 1.7}
        for branch in (":branch", ":front"):
            assert frozenset((log["hall"], group + branch)) in edges
        for r in middle.rows:
            if r.get("via"):
                assert frozenset((r["via"], r["id"])) in edges


def test_mismatched_prediction_cannot_be_substituted_for_approved_evidence():
    import pytest
    from tools.layout18.design import explore

    c = program(inputs()["Base"])
    with pytest.raises(ValueError, match="Stale"):
        explore(
            c, mode="semantic", prediction={"global": None, "local": {}, "links": [["entry", "内科", 20]]}
        )


def test_joint_search_rejects_even_an_essential_door_when_its_endpoints_are_forbidden():
    from tools.layout18.design import explore

    case = program(inputs()["Base"])
    case["separate"] = [["windlock", "lobby"]]
    results, log = explore(case, mode="semantic", budget=1, limit=1)
    assert not results
    assert any("forbidden_access:windlock/lobby" in t["issues"] for t in log["trials"])
    assert log["feedback"]["relaxed"] == []
