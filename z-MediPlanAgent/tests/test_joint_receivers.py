"""Exercise physical receivers, not just pairwise potential graph edges."""
from layout_engine.coordination_graph import coordinate


def test_two_openings_must_share_the_actual_wall_without_overlapping():
    polygon = dict(exterior=[[0, 0], [25, 0], [25, 25], [0, 25]])
    p = dict(layout_site=dict(units="m", boundary=dict(polygon=polygon),
                              buildable_areas=[dict(polygon=polygon)]))
    edges = [dict(id=key, type="door", level="must", roles=["staff"], width=1.6,
                  a="work", b="passage") for key in ("one", "two")]
    g = dict(nodes={k: dict(group="back") for k in ("work", "passage")}, relations=edges)
    sizes = {k: dict(short=2.4, area=8, cap=35) for k in g["nodes"]}

    def solve(end):
        return coordinate(p, g, sizes, {}, exact=True, budget=.3, seed=11,
                          gate_anchor_tolerance=7.8, retain={
                              "work": [40, 40, 81, end], "passage": [81, 40, 120, end]})

    assert solve(75)["status"] == "INFEASIBLE"
    clear = solve(81)
    assert set(clear["boxes"]) == set(g["nodes"])
    from layout_engine.fit_detail import cuts

    a, b = cuts(g, clear)
    assert abs(a["point"][1] - b["point"][1]) >= 1.7 - 1e-7


def test_four_cuts_reuse_the_proved_centres():
    polygon = dict(exterior=[[0, 0], [25, 0], [25, 25], [0, 25]])
    p = dict(layout_site=dict(units="m", boundary=dict(polygon=polygon),
                              buildable_areas=[dict(polygon=polygon)]))
    edges = [dict(id=str(i), type="door", level="must", roles=["staff"], width=1.6,
                  a="office", b="work") for i in range(4)]
    g = dict(nodes={k: dict(group="back") for k in ("office", "work")}, relations=edges)
    sizes = {k: dict(short=2.4, area=8, cap=35) for k in g["nodes"]}
    q = coordinate(p, g, sizes, {}, exact=True, budget=.3, seed=11,
                   gate_anchor_tolerance=7.8, retain={
                       "office": [40, 40, 81, 113], "work": [81, 40, 120, 113]})
    from layout_engine.fit_detail import cuts

    schedule = cuts(g, q)
    assert len(schedule) == 4
    for door in schedule:
        assert round(10 * door["point"][1]) == q["landing_intervals"][door["id"]]["centre_dm"]


def test_clinic_pair_follows_service_and_does_not_pick_equipment_control():
    from layout_engine.receiver_projection import service_pair

    rooms = dict(scan=dict(service="img", kind="hall"), control=dict(service="img", kind="service_work_area"),
                 wait=dict(service="med", kind="hall"), office=dict(service="med", kind="office"),
                 consult=dict(service="med", kind="consultation"))
    nodes = {k: dict(kind="waiting" if k in ("scan", "wait") else "room") for k in rooms}
    edges = [dict(type="door", level="must", a=k, b="hub",
                  roles=["staff"] if k in ("control", "office") else ["staff", "patient"]) for k in nodes]
    g = dict(nodes=nodes | dict(hub=dict(kind="traffic")), relations=edges)
    assert service_pair(dict(rooms=rooms), g) == ["wait", "office"]


def test_entry_window_moves_only_the_soft_hint():
    from layout_engine.receiver_projection import gate_bounds

    site = dict(entrance_anchors=[dict(id="gate", point=[40, 0])],
                boundary=dict(polygon=dict(exterior=[[0, 0], [80, 0], [80, 60], [0, 60]])))
    p = dict(layout_site=site)
    g = dict(nodes={"hall": dict(group="public"), "receive": dict(group="back")},
             relations=[dict(a="receive", b="@gate", type="interface", level="must", id="entry", width=1.6),
                        dict(a="hall", b="receive", type="door", level="must", id="contact")])
    sizes = dict(receive=dict(area=10, cap=24, short=2.4, aspect=20))
    hint = {"hall": [110, 100, 180, 160]}
    out, failures = gate_bounds(p, g, sizes, 7, hint)
    assert hint["hall"] == [110, 100, 180, 160]
    assert out["hall"] == [172, 100, 242, 160]
    assert failures[0]["affected"] == ["receive", "hall"]
    assert failures[0]["shift_dm"] == 62


def test_two_adjacent_entries_can_share_clear_approach_margin():
    from ortools.sat.python import cp_model as cp
    from layout_engine.receiver_fronts import ReceiverFronts

    m = cp.CpModel()
    fronts = ReceiverFronts()
    for gate in ("main", "side"):
        fronts.gate("hall", 1, gate, 26)
    fronts.apply(m, {"hall": (92, 60)})
    assert cp.CpSolver().solve(m) in (cp.OPTIMAL, cp.FEASIBLE)


def test_same_service_office_precedes_break_room():
    from layout_engine.receiver_projection import service_pair

    rooms = {k: dict(kind=kind, service="unit") for k, kind in (
        ("wait", "hall"), ("consult", "consultation"), ("rest", "staff_support"), ("work", "office"))}
    nodes = {k: dict(kind="waiting" if k == "wait" else "room") for k in rooms}
    links = [dict(type="door", level="must", a=k, b="hub",
                  roles=["staff"] if k in ("rest", "work") else ["patient", "staff"]) for k in nodes]
    g = dict(nodes=nodes | dict(hub=dict(kind="traffic")), relations=links)
    assert service_pair(dict(rooms=rooms), g) == ["wait", "work"]


def test_unverified_portfolio_slot_does_not_shift_the_pose_index():
    from layout_engine.regional_portfolio import original_state

    boxes = {"one": [0, 0, 4, 3], "two": [4, 0, 8, 3]}
    nodes = {k: dict(group="unit") for k in boxes}
    offers = [dict(result=dict(status="UNKNOWN")),
              dict(ports={}, result=dict(status="verified", plan=dict(boxes=boxes)))]
    state = original_state(dict(nodes=nodes), {"unit": list(boxes)}, {"unit": offers}, {}, boxes)
    assert state == {"unit": [0, 0, 80, 30, 0]}


def test_refit_retains_the_original_approach_window():
    from layout_engine.edge_refit import revise

    polygon = dict(exterior=[[0, 0], [40, 0], [40, 40], [0, 40]])
    p = dict(layout_site=dict(units="m", boundary=dict(polygon=polygon),
                              buildable_areas=[dict(polygon=polygon)],
                              entrance_anchors=[dict(id="work", point=[10, 0])]))
    graph = dict(nodes={"room": dict(group="back")},
                 relations=[dict(a="room", b="@work", id="entry", level="must",
                                 type="interface", width=1.6, roles=["staff"])])
    sizes = {"room": dict(short=2.4, area=10, cap=100, aspect=10)}
    base = dict(boxes={"room": [15, 8, 22, 12]}, gates={"entry": [17.6, 1]},
                partition=dict(joint_macro=dict(capacity_refinement={})))

    def shift(model, rects):
        model.add(rects["room"][0] >= 170)

    q = revise(p, graph, sizes, base, [], .2, 11, 40, ["room"], 7.8, constrain=shift)
    assert q["status"] == "INFEASIBLE"  # door centre >= 18.4 m, approach ends at 17.8
    q = revise(p, graph, sizes, base, [], .2, 11, 40, ["room"], 7.8)
    assert "boxes" in q and q["gates"]["entry"][0] <= 17.8
    assert q["gate_anchor_tolerance"] == 7.8


def test_repair_scope_reports_relative_slide_and_releases_only_the_endpoints():
    from layout_engine.port_compatibility import compatibility
    from layout_engine.receiver_projection import repair_scope

    nodes = {k: dict(group="back") for k in ("work", "hall", "office")}
    edge = dict(a="work", b="hall", type="door", level="must", id="pass", width=1.1,
                roles=["staff"], face="E")
    g = dict(nodes=nodes, relations=[edge])
    sizes = {k: dict(short=2.4, area=8, cap=30) for k in nodes}
    compat = compatibility({}, g, sizes, {})
    hints = dict(work=[0, 0, 40, 40], hall=[65, 35, 100, 66], office=[100, 100, 140, 140])
    result = repair_scope(g, {}, compat, hints)
    assert result["release"] == ["hall", "work"]
    issue, = result["conflicts"]
    assert issue["id"] == "pass"
    assert issue["required_dm"] == 18
    option, = issue["move_b"]
    assert option["normal_dm"] == -25 and option["tangent_dm"] == [-48, -13]
    assert option["minimum_l1_dm"] == 38
    hints["hall"] = [40, 22, 75, 53]
    assert not repair_scope(g, {}, compat, hints)["conflicts"]


def test_connecting_leaf_uses_member_port_and_does_not_move_the_witness():
    from copy import deepcopy
    from layout_engine.port_compatibility import compatibility
    from layout_engine.receiver_projection import attach_hints, repair_scope
    from test_capacity_metric_handoff import example

    p, g, sizes, pool = example(40)
    trial = dict(boxes={"H": [11, 11, 15, 16]}, state={"H": [110, 110, 150, 160]})
    original = deepcopy(trial)
    result, progress = attach_hints(p, g, sizes, pool, trial)
    assert trial == original
    assert result["H"] == trial["state"]["H"]
    assert {r["unit"] for r in progress["placed"]} == {"pod"}
    assert not repair_scope(g, pool, compatibility(p, g, sizes, pool), result)["conflicts"]
