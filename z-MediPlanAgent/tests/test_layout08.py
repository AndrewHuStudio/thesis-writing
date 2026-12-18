"""Behavior at the existing option / adoption boundary."""

from copy import deepcopy
from experiments.layout07bf.cases import job
from tools.layout07 import explore


def options(case):
    state = {"project": (1, case["project"]), "design_brief": (1, case["brief"])}
    return explore(
        dict(project_revision=1, brief_revision=1, decision="二维组团试排"),
        lambda keys: {k: state[k] for k in keys},
    )


def test_mosaic_produces_usable_multidirectional_service_without_mutating_program():
    case = job("D")
    case["project"]["joint_program"].update(generator="layout08", mandatory_halls=["brief:waitB:1"])
    original = deepcopy(case)
    result = options(case)
    assert case == original
    assert result["journal"]["generator"] == "layout08"
    assert result["comparison"]
    assert any(
        m["fit"] == 15
        and m["through"] >= 8
        and m["nurses_at_hall"] == 2
        and m["external_clinics"] >= 5
        and m["equipment_failed"] == 0
        and m["extended"]["complete"] == 15
        for m in result["comparison"]
    )
    assert any(
        r["unions"] and all(v["height"] > 0 for v in r["design"]["cells"].values())
        for r in result["alternatives"]
    )
    assert all(
        len(a["metrics"]["seats"]) == 2 and min(a["metrics"]["seats"]) >= 6
        for a in result["alternatives"]
    )


def test_independent_run_reader_does_not_reward_splitting_a_corridor():
    from experiments.layout08.measure import fronts
    from shapely import box

    shapes = {str(i): box(4 * i, 0, 4 * i + 4, 5) for i in range(5)}
    doors = [
        dict(from_id=str(i), to_id="segment" + str(i), segment=[[4 * i + 1, 0], [4 * i + 2.2, 0]])
        for i in range(5)
    ]
    runs, depths, dirs = fronts(shapes, doors, shapes)
    assert runs == [list("01234")] and set(depths.values()) == {5} and set(dirs.values()) == {"S"}
    doors[-1]["segment"] = [[20, 1], [20, 2.2]]
    assert fronts(shapes, doors, shapes)[0] == [list("0123"), ["4"]]


def test_multiwall_seats_leave_every_door_connected_and_never_overlap():
    from shapely import box, LineString, union_all
    from tools.layout_use import waiting_test, clear_after_seating

    hall = box(0, 0, 8, 8)
    openings = [
        dict(from_id="h", to_id=str(i), segment_m=[[3.4, y], [4.6, y]]) for i, y in enumerate((0, 8))
    ]
    audit = dict(
        openings=openings,
        circulation=[dict(kind="patient", parts=[dict(space_id="h", points_m=[[4, 0], [4, 8]])])],
    )
    seats = waiting_test("h", hall, audit, multiple_walls=True)["seats"]
    geom = union_all([box(*r) for r in seats])
    assert len(seats) > len(waiting_test("h", hall, audit)["seats"])
    assert abs(geom.area - len(seats) * 0.72) < 1e-7
    assert geom.distance(LineString([[4, 0], [4, 8]])) >= 0.6 - 1e-7
    assert clear_after_seating(hall, [LineString(d["segment_m"]) for d in openings], seats)


def test_no_setback_and_impossible_anchors_cannot_be_promoted():
    from core.tools import ToolError
    import pytest

    case = job("S")
    p = case["project"]
    p["joint_program"]["generator"] = "layout08"
    areas = p["layout_site"].pop("buildable_areas")
    with pytest.raises(ToolError, match="setback"):
        options(case)
    p["layout_site"]["buildable_areas"] = areas
    p["fixed_objects"] = [dict(areas[0], id="reserved")]
    with pytest.raises(ToolError, match="Empty site"):
        options(case)


def test_overfilled_waiting_cannot_be_issued():
    case = job("S")
    case["project"]["joint_program"]["generator"] = "layout08"
    case["project"]["waiting_units"][0]["minimum_seats"] = 100
    outcome = options(case)
    assert not outcome["alternatives"] and not outcome["comparison"]
    assert any("area_conflict" in str(a) for a in outcome["journal"]["attempts"])


def test_hall_minima_are_resolved_once_but_double_input_stays_invalid():
    from core.tools import ToolError
    import pytest

    case = job("D")
    p = case["project"]
    p["joint_program"].update(
        generator="layout08",
        hall_minima={u["hall"]: u["minimum_seats"] for u in p["waiting_units"]},
    )
    with pytest.raises(ToolError, match="explicit waiting"):
        options(case)
    del p["waiting_units"]
    outcome = options(case)
    assert any(m["fit"] == 15 and m["through"] == 15 for m in outcome["comparison"])
    assert "waiting_units" not in p
