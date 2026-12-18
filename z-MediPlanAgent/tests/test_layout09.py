"""Shape audit and joint frontage regression tests."""

import pytest
from shapely import box, union_all
from tools.layout09.integrity import envelope, slots


def test_exterior_cut_survives_zero_hole_count():
    plain = box(0, 0, 23, 28)
    blind = plain.difference(box(9, 8, 12, 29))
    m = envelope(blind)
    assert m["inside"] == 0 and m["open"] == 60 and m["slit4"] == 60
    assert m["slit1"] == 0 and m["deepest"] == 20
    assert envelope(plain)["open"] == 0
    ring = plain.difference(box(3, 3, 20, 25))
    assert envelope(ring)["inside"] == 374 and envelope(ring)["slit4"] == 0
    # A stepped external edge has no opposite wall to form a slot.
    step = plain.difference(box(0, 18, 12, 30))
    assert envelope(step)["open"] > 0 and not slots(step, 8)


def test_slots_ignore_corner_retreat_and_follow_turns():
    mass = union_all([box(0, 0, 10, 10), box(9, 0, 11, 3), box(9, 8, 11, 10)])
    assert slots(mass, 4) == []
    assert sum(g.area for g in slots(mass, 6)) == pytest.approx(5)
    assert envelope(mass)["deepest"] == 1
    assert envelope(mass)["slit4"] == 0
    # Two opposed slots, one only 18 cm across.
    m = box(0, 0, 20, 20) - union_all([box(4, 15, 4.18, 21), box(14, -1, 19, 5)])
    assert envelope(m)["slit1"] == pytest.approx(0.9)
    assert envelope(m)["slit8"] == pytest.approx(25.9)


def test_flood_matches_sweep_for_corner_step_chamfered_slot_and_hole():
    from experiments.layout09.check import contour
    from shapely.affinity import rotate

    mass = box(0, 0, 24, 30) - union_all(
        [
            box(0, 21, 4, 32),
            box(6, 5, 8, 15),
            box(10, 19, 14, 31),
            box(14, 19, 18, 21),
            box(23, 0, 24, 3),
        ]
    )
    for angle in range(0, 360, 90):
        g = rotate(mass, angle)
        independent = contour(g)
        assert independent["inside"] == 20
        # Nine metres between the two vertical walls, plus a 4 m by 2 m side pocket.
        assert independent["slit4"] == 9 * 4 + 4 * 2
        assert all(envelope(g)[k] == v for k, v in independent.items())


def explore_test(case):
    from tools.layout07 import explore

    state = {"project": (1, case["project"]), "design_brief": (1, case["brief"])}
    return explore(
        dict(project_revision=1, brief_revision=1, decision="整体空间试排"),
        lambda keys: {k: state[k] for k in keys},
    )


def test_two_districts_keep_required_clinics_seating_and_feedback():
    from copy import deepcopy
    from experiments.layout07bf.cases import job

    case = job("D")
    case["project"]["joint_program"].update(generator="layout09", mandatory_halls=["brief:waitB:1"])
    before = deepcopy(case)
    raw = explore_test(case)
    assert case == before
    assert raw["journal"]["generator"] == "layout09"
    assert raw["journal"]["feedback"]["from_m"] > 0
    assert any(a["design"]["cycle"] == 1 for a in raw["alternatives"])
    first = raw["comparison"][0]
    assert first["fit"] == first["extended"]["complete"] == first["clinics"] == 15
    assert len(first["seats"]) == first["nurses_at_hall"] == 2 and min(first["seats"]) >= 6
    assert first["equipment_failed"] == 0 and first["void"] == 0
    outline = raw["alternatives"][first["candidate"] - 1]["design"]["outline"]
    assert outline["slit4"] == 0 and outline["hull_fill"] > 0.82


def test_no_area_is_created_on_a_blocked_site():
    from experiments.layout07bf.cases import job
    from core.tools import ToolError

    case = job("D")
    project = case["project"]
    project["joint_program"].update(generator="layout09")
    project["fixed_objects"] = [project["layout_site"]["boundary"]]
    with pytest.raises(ToolError) as exc:
        explore_test(case)
    assert exc.value.code == "no_buildable_area"
