"""Public geometry and use checks for the offline 02E experiment."""
import pytest
from shapely import box

pytest.importorskip("ortools")


def test_turn_is_one_passable_space_with_no_duplicate_area():
    from experiments.layout02e import merge_parts

    joined = merge_parts([box(0, 0, 12000, 2000), box(0, 2000, 2000, 8000)])
    assert joined.area == 36000000
    assert joined.geom_type == "Polygon" and len(joined.interiors) == 0
    assert not joined.covers(box(3500, 3500, 4500, 4500))
    for end in (box(12000, 2000, 14000, 8000), box(0, 1500, 2000, 8000),
                box(11000, 2000, 13000, 8000)):
        with pytest.raises(ValueError):
            merge_parts([box(0, 0, 12000, 2000), end])


def test_activity_plan_must_also_fit_handwash_and_clearance():
    from experiments.layout02e_use import station
    from itertools import combinations

    def trial(w, h):
        return station({"bed": [w-1.55, 0, w, 2.8], "desk": [w-1.65, h-1.85, w, h],
                        "lane": [.05, 0, 1.25, h]}, box(0, 0, w, h))

    fit = trial(3, 5.5)
    assert fit["basin"][2]-fit["basin"][0] == pytest.approx(.45)
    assert fit["basin"][2] == 3
    zones = [box(*fit[k]) for k in ("bed", "desk", "lane", "basin", "washing")]
    assert all((a & b).area < 1e-7 for a, b in combinations(zones, 2))
    assert trial(3.5, 5) is None
    assert station(None, box(0, 0, 4, 4)) is None


def test_budget_counts_both_arms_and_never_assigns_a_target_to_unspecified_traffic():
    from experiments.layout02e import budget_limits

    assert budget_limits(32, 12) == (21.25, 56)
    assert budget_limits(36, 6) == (24, 63)
    assert budget_limits(None, 8) == (24, 63)


def test_transfer_tail_is_measured_even_if_the_corridor_area_matches():
    from experiments.layout02e_use import reach

    wall = box(0,0,11,2)
    central, short = reach(wall, [[[0,1],[11,1]]]), reach(wall, [[[9.75,0],[11,1]]])
    assert central["covered"] == pytest.approx(13.2)
    assert short["covered"] < 3
    assert short["distance"] > 9.5
    assert central["distance"] < 1.1


def test_corner_uses_opposite_shared_segment_without_changing_the_room_or_edge():
    from experiments.layout02e_corner import opposite
    from experiments.layout02e_use import fit_rooms
    from shapely import union_all
    from copy import deepcopy

    shapes = {"exam":box(0,0,3,5.5), "hall":box(0,-2,5,0),
              "rear":union_all([box(0,5.5,5,7.5),box(3,0,5,5.5)])}
    doors = [dict(id="lower",from_id="exam",to_id="hall",segment=[[.9,0],[2.1,0]]),
             dict(id="corner",from_id="exam",to_id="rear",segment=[[3,2.15],[3,3.35]])]
    plan = {"spaces":[dict(id=k,polygon=dict(exterior=list(v.exterior.coords),holes=[]))
                      for k,v in shapes.items()], "openings":doors}
    before = deepcopy(plan)
    types = {"exam":"consultation","hall":"corridor","rear":"corridor"}
    assert fit_rooms(plan,types,True)[1]["exam"] is None
    fixed = opposite(plan,types)
    assert before == plan and plan["spaces"] == fixed["spaces"]
    assert fixed["openings"][1]["to_id"] == "rear"
    assert fixed["openings"][1]["segment"][0][1] == 5.5
    assert fit_rooms(fixed,types,False)[1]["exam"]
