"""Reserved fronts, frozen supports, independent area checks and proposal provenance."""
from copy import deepcopy

import pytest

from layout_engine import floor_observation as obs
from layout_engine.handoff11 import strip


def fixture():
    # A real U-shaped recess in a small test parcel. The opposing ends both touch
    # a frozen support on their back wall. The protected carrier is the upper bar.
    boxes = dict(top=[5, 10, 20.4, 13.2], bottom=[5, 2.4, 20.4, 5],
                 spine=[2, 2.4, 5, 13.2], supply=[6, .4, 10, 2.4], wing=[9, 13.2, 14, 15.2])
    p = dict(gross=[20, 300])
    c = dict(exterior_uses=[dict(node="top", side=1, use="protected", depth=4)],
             reserve_domain=dict(exterior=[[0,0],[24,0],[24,20],[0,20]]))
    plan = dict(reference_pitch=8, doors=[], boxes=boxes)
    return p, c, plan


def test_mixed_pocket_is_cut_on_the_actual_protected_face():
    p, c, plan = fixture()
    z = obs.balance(p, c, plan)
    part = max(z["pockets"], key=lambda i:i["axis_m2"])
    assert (part["axis_m2"], part["protected_m2"], part["residual_m2"]) == (77, 67.76, 9.24)
    assert part["residual"][0]["bounds"] == [5, 5, 20.4, 5.6]
    assert z["shell_m2"] > z["axis_m2"]
    assert strip([50, 100, 204, 132], c["exterior_uses"][0]) == [50, 56, 204, 100]


def test_union_cannot_double_count_or_delete_any_axis_hole():
    p,c,plan = fixture()
    z = obs.balance(p, c, plan)
    c["exterior_uses"].append(dict(node="bottom", side=3, use="recess", depth=2.6))
    u = obs.balance(p,c,plan)
    assert u["protected_gap_m2"] == 77 and u["pockets"][0]["residual"] == []
    assert z["shell_m2"] == u["shell_m2"]
    assert z["unassigned_m2"] == u["unassigned_m2"] == 77
    assert z["axis_holes"] == u["axis_holes"]


def test_change_of_reserved_depth_cannot_reuse_previous_measurement(monkeypatch):
    from layout_engine import floor_concept
    monkeypatch.setattr(floor_concept, "failures", lambda *a: ())
    p,c,plan = fixture()
    row = dict(plan=plan)
    first = obs.measured(p, {}, c, row)
    c["exterior_uses"][0]["depth"] = 3
    second = obs.measured(p, {}, c, row)
    assert first["protected_gap_m2"] == 67.76
    assert second["protected_gap_m2"] == 52.36


def test_occupied_reserve_cannot_be_credited_or_verified(monkeypatch):
    from layout_engine import floor_concept
    monkeypatch.setattr(floor_concept, "failures", lambda *a: ())
    p,c,plan = fixture()
    row = dict(plan=plan)
    blocked = deepcopy(plan)
    blocked["boxes"]["bottom"][3] = 6
    item = {}
    assert not obs.compare(p,{},c,row,dict(plan=blocked, errors=[]),item)
    assert item["decision"] == "outdoor"
    assert item["delta"]["boxes"] == {"bottom": [plan["boxes"]["bottom"], blocked["boxes"]["bottom"]]}
    assert item["measured"]["protected_gap_m2"] == 0

def support_fixture():
    p,c,plan = fixture()
    ring = dict(polygon=c["reserve_domain"])
    p.update(layout_site=dict(units="m", boundary=ring, buildable_areas=[ring]))
    g = dict(nodes={k:dict(group="public") for k in plan["boxes"]},
             relations=[dict(id="service", type="door", level="must", a="bottom", b="supply",
                             roles=["staff"])])
    sizes = {k:dict(area=1, cap=100, short=1, aspect=12) for k in plan["boxes"]}
    sizes["top"]["short"] = 3
    sizes["bottom"]["short"] = 2.4
    return p,c,plan,g,sizes


def test_conditional_interval_and_actual_support_only():
    from layout_engine.refit_bounds import boundary_move
    from layout_engine.floor_check import envelope
    from layout_engine.edge_refit import revise
    from layout_engine.handoff11 import reserve
    from layout_engine.fit_detail import cuts

    p,c,plan,g,sizes = support_fixture()
    z = obs.balance(p,c,plan)
    gaps = envelope(plan)["voids"]
    base = dict(boxes=plan["boxes"], gates={})
    move = boundary_move(g,sizes,base,gaps,z,32)
    assert move["interval_dm"] == [44,50]
    assert move["moving"] == ["bottom","supply"]
    assert move["anchors"]["bottom"] == {"supply":["service"]}

    def attempt(chosen):
        return revise(p,g,sizes,base,gaps,.32,1,32,pitch=8, target=z,
                      constrain=lambda m,r:reserve(m,r,c),boundary=chosen)

    # Ample space permits widening. Do not infer a forced translation.
    free = attempt(move | dict(moving=["bottom"]))
    assert free["status"] in ("OPTIMAL", "FEASIBLE")
    assert free["boxes"]["bottom"][1:4:2] == [2.4, 5.6]
    # With no spare width under this member cap the support must move.
    sizes["bottom"]["cap"] = 36.48
    aligned = attempt(move)
    assert aligned["status"] in ("OPTIMAL","FEASIBLE")
    assert aligned["boxes"]["bottom"][3] == 5.6
    assert aligned["boxes"]["top"] == plan["boxes"]["top"]
    assert aligned["boxes"]["wing"] == plan["boxes"]["wing"]
    assert aligned["boxes"]["supply"][3] == aligned["boxes"]["bottom"][1]
    assert aligned["boxes"]["supply"][3] >= 3
    assert cuts(g,aligned)[0]["roles"] == ["staff"]
    assert attempt(move | dict(moving=["bottom"]))["status"] == "INFEASIBLE"
    assert attempt(move | dict(target_dm=43))["status"] == "INFEASIBLE"


@pytest.mark.parametrize("rotated", [False, True])
def test_other_depth_and_axis_without_fixed_template(rotated):
    from layout_engine.refit_bounds import boundary_move
    from layout_engine.floor_check import envelope

    p,c,plan,g,sizes = support_fixture()
    c["exterior_uses"][0]["depth"] = 3.1
    if rotated:
        plan["boxes"] = {k:[y,x,v,u] for k,(x,y,u,v) in plan["boxes"].items()}
        c["exterior_uses"][0]["side"] = 0
        assert not obs.balance(p,c,plan)["outdoor"][0]["clear"]
        c["reserve_domain"]["exterior"] = [[y,x] for x,y in c["reserve_domain"]["exterior"]]
    z = obs.balance(p,c,plan)
    gaps = envelope(plan)["voids"]
    move = boundary_move(g,sizes,plan,gaps,z,32)
    assert move["interval_dm"] == [35,50]
    assert move["axis"] == (0 if rotated else 1)
    assert boundary_move(g,sizes,plan,gaps,z,12) is None


def test_proposal_delta_is_relative_to_last_accepted_coordinates():
    initial = dict(boxes={"A":[1,1,4,7],"B":[4,1,6,7]})
    adopted = deepcopy(initial)
    adopted["boxes"]["A"][0] = 0
    proposal = deepcopy(adopted)
    proposal["boxes"]["B"][2] = 8
    assert set(obs.delta(adopted,proposal)["boxes"]) == {"B"}
