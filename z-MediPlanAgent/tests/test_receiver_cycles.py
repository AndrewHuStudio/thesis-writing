"""Geometric consistency across three linked receivers in the actual macro CP."""
from layout_engine.coordination_graph import coordinate


def case(link="door", level="must", face="E"):
    polygon = dict(exterior=[[0, 0], [40, 0], [40, 40], [0, 40]])
    p = dict(layout_site=dict(units="m", boundary=dict(polygon=polygon),
                              buildable_areas=[dict(polygon=polygon)]))
    nodes = {k: dict(group="pod" if k in ("a", "b") else "back") for k in ("a", "b", "x", "y")}
    edges = [dict(id=k, a=u, b=v, type=kind, level=priority, roles=["staff"], width=1.1)
             for k, u, v, kind, priority in (("left", "x", "a", "door", "must"),
                                              ("right", "b", "y", "door", "must"),
                                              ("bridge", "y", "x", link, level))]
    plan = dict(boxes={"a": [0, 0, 4, 4], "b": [4, 0, 8, 4]})
    row = dict(result=dict(status="verified", plan=plan), graph=dict(relations=[]),
               ports=dict(left="W", right=face))
    return p, dict(nodes=nodes, relations=edges), {k: dict(short=2, area=6, cap=80) for k in nodes}, row


def test_two_simultaneous_contacts_can_force_their_receivers_apart():
    p, g, sizes, row = case()
    trial = coordinate(p, g, sizes, {"pod": [row]}, exact=True, gate_anchor_tolerance=8, budget=.25)
    assert trial["status"] == "INFEASIBLE"
    from layout_engine.port_compatibility import receiver_conflicts

    conflict, = receiver_conflicts(g, row, sizes)
    assert conflict["gap_dm"] == 80
    assert conflict["ports"] == ["left", "right"]
    assert conflict["receivers"] == ["x", "y"]
    assert conflict["contact"] == "bridge"


def test_only_required_physical_contacts_can_exclude_an_offer():
    from layout_engine.port_compatibility import receiver_conflicts

    for link, level, blocks in (("wall", "must", True), ("window", "must", True),
                                ("door", "prefer", False), ("reachable", "must", False),
                                ("serves", "must", False), ("near", "must", False)):
        _, g, sizes, row = case(link, level)
        assert bool(receiver_conflicts(g, row, sizes)) == blocks


def test_perpendicular_offer_keeps_all_three_doors():
    p, g, sizes, row = case(face="N")
    trial = coordinate(p, g, sizes, {"pod": [row]}, exact=True, gate_anchor_tolerance=8, budget=.25)
    assert set(trial["landing_intervals"]) == {"left", "right", "bridge"}
    from layout_engine.port_compatibility import receiver_conflicts

    assert receiver_conflicts(g, row, sizes) == []


def test_distinct_receivers_share_the_actual_length_of_one_face():
    from layout_engine.port_compatibility import receiver_conflicts

    def conflicts(length, kinds):
        edges = [dict(id=str(i), a="hall", b=k, type=typ, level="must")
                 for i, (k, typ) in enumerate(kinds)]
        graph = dict(relations=edges)
        plan = dict(boxes={"hall": [0, 0, 3, length]})
        ports = {e["id"]: "W" for e in edges}
        row = dict(result=dict(plan=plan), ports=ports)
        return receiver_conflicts(graph, row, {k: dict(short=2.4) for k, _ in kinds})

    pair = [("wait", "open"), ("staff", "door")]
    issue, = conflicts(3.8, pair)
    assert (issue["required_dm"], issue["available_dm"]) == (42, 38)
    assert not conflicts(4.2, pair)
    triple = [(name, "door") for name in ("spine", "clinic_1", "clinic_2")]
    issue, = conflicts(5.4, triple)
    assert (issue["required_dm"], issue["available_dm"]) == (62, 54)
    assert not conflicts(6.2, triple)
    assert not conflicts(3.8, [("staff", "door"), ("staff", "door")])
    assert not conflicts(3.8, [("wait", "near"), ("staff", "door")])


def test_free_region_retains_each_shape_and_obeys_a_prescribed_receiving_side():
    from layout_engine.regional_portfolio import local_portfolio
    from layout_engine.fit_detail import cuts

    nodes = {k:dict(kind="traffic", group=k, transit=True) for k in ("x","a","b","y")}
    edges = [dict(id=u+v, a=u, b=v, type="door", level="must", roles=["staff"])
             for u,v in [("x","a"),("a","b"),("b","y")]]
    sizes = {k:dict(short=2, area=8, cap=36) for k in nodes}
    graph = dict(relations=edges, nodes=nodes)
    region = dict(id="two", members=["a","b"], units=["a","b"])
    def candidate(k, ports, width):
        return dict(graph=dict(relations=[]), ports=ports, unit=k,
                    result=dict(status="verified", plan=dict(boxes={k:[0,0,width,4]})))

    pool = {"a":[candidate("a",dict(xa="W", ab="E"), n) for n in (4,5)],
            "b":[candidate("b",dict(ab="W", by="E"), 4)]}
    for prescribed in (None, {"xa":3}):
        row = local_portfolio(graph,sizes,region,pool,{},seed=17,budget=.25,receiving=prescribed)
        witness = row["witness"]
        assert set(witness["boxes"]) == set(nodes)
        assert {d["id"] for d in cuts(graph, witness)} == {"xa","ab","by"}
        if prescribed:
            assert "local_orientation" not in witness
            # The assignment is the member's face. Its receiver touches from the north.
            assert row["offer"]["ports"]["xa"] == "N"
            assert witness["boxes"]["a"][3] == witness["boxes"]["x"][1]
        else:
            assert witness["local_orientation"] == {"a":[0,8]}
