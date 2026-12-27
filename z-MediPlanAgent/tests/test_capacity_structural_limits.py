"""A hall must be able to change length before exact regional poses are locked."""

from layout_engine.coordination_graph import coordinate
from layout_engine.floor_concept import structural_limits
from layout_engine.regional_portfolio import solve_portfolios


def test_capacity_respects_public_axis_before_freezing_room_poses():
    polygon = dict(exterior=[[0, 0], [40, 0], [40, 32], [0, 32]])
    site = dict(units="m", boundary=dict(polygon=polygon), buildable_areas=[dict(polygon=polygon)],
                entrance_anchors=[dict(id="main", point=[0, 16])])
    project = dict(layout_site=site, gross=[10, 200])
    concept = dict(pitch=7.8, orientation={"hall": 0}, min_length={"hall": 15.6}, clear_span=["hall"])
    ctl = dict(solver_mode="site-capacity/1", pitch=concept["pitch"])
    nodes = {"hall": dict(group="public"), "A": dict(group="pod"), "B": dict(group="pod")}
    door = dict(type="door", level="must", width=1.2, roles=["patient"])
    entry = door | dict(id="gate", a="hall", b="@main", type="interface", face="W", width=2.4)
    access = door | dict(id="access", a="hall", b="A")
    graph = dict(nodes=nodes, relations=[entry, access, door | dict(id="inner", a="A", b="B")])
    sizes = {key: dict(area=12, short=3, cap=18) for key in ("A", "B")}
    sizes["hall"] = dict(area=20, short=3, cap=100, aspect=6)
    port = access | dict(type="interface", a="A", b="@hall")
    plan = dict(boxes={"A": [0, 0, 4, 4], "B": [4, 0, 8, 4]})
    offer = dict(unit="pod", graph=dict(relations=[port]), ports={"access": "W"},
                 result=dict(status="verified", plan=plan))
    pool = {"pod": [offer]}

    def guards(model, rects):
        structural_limits(model, rects, concept)

    # Same exact cells, door and entrance tolerance, with the hall still movable.
    witness = coordinate(project, graph, sizes, pool, exact=True, seed=4, budget=1,
                         constrain=guards, gate_anchor_tolerance=concept["pitch"])
    assert "state" in witness, witness["status"]

    result = solve_portfolios(project, graph, sizes, {"pod": ["A", "B"]}, pool, {}, ctl, guards,
                              seed=4, budget=1, skeleton_budget=0.2)
    macro = result["partition"]["joint_macro"]
    assert "state" in macro, macro["status"]
    assert "state" in result, (result["status"], macro["boxes"]["hall"])
    assert set(result["boxes"]) == set(nodes)
    for solution in (macro, result):
        x0, y0, x1, y1 = solution["boxes"]["hall"]
        assert round(x1 - x0, 6) >= concept["min_length"]["hall"]
        assert round(y1 - y0, 6) <= concept["pitch"] + 0.4
        assert abs(solution["gates"]["gate"][0] - 16) <= concept["pitch"] + 1e-7
