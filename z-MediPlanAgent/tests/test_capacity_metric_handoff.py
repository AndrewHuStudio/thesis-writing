"""Metric assembly must survive a misleading full-bay reservation."""
from layout_engine.capacity_refinement import refine
from layout_engine.fit_detail import cuts
from layout_engine.port_compatibility import compatibility


def example(extent):
    poly = dict(exterior=[[0, 0], [extent, 0], [extent, extent], [0, extent]])
    p = dict(gross=[10, 180], layout_site=dict(
        units="m", boundary=dict(polygon=poly), buildable_areas=[dict(polygon=poly)],
        entrance_anchors=[dict(id="main", point=[0, extent / 2])]))
    e = dict(id="join", a="H", b="A", type="door", level="must", width=1.1, roles=["staff"])
    g = dict(nodes={"H": dict(group="public"), "A": dict(group="pod"), "B": dict(group="pod")},
             relations=[e, e | dict(id="room", a="A", b="B"),
                        e | dict(id="main", b="@main", type="interface", face="W")])
    opt = dict(unit="pod", graph=dict(relations=[e | dict(a="A", b="@H", type="interface")]),
               ports={"join": "W"}, result=dict(status="verified", plan=dict(
                   boxes={"A": [0, 0, 3, 3], "B": [3, 0, 6, 3]})))
    sizes = {"H": dict(area=10, short=2, cap=60, aspect=4),
             "A": dict(area=7, short=2, cap=12), "B": dict(area=7, short=2, cap=12)}
    return p, g, sizes, {"pod": [opt]}


def test_two_units_can_share_a_single_reference_bay():
    p, g, sizes, pool = example(11)
    q = refine(p, g, sizes, pool, compatibility(p, g, sizes, pool), 7.8, budget=1.4, seed=4)
    assert "boxes" in q, q["status"]
    assert q["capacity_refinement"]["capacity"]["status"] == "CAPACITY_GRID_TOO_COARSE"
    assert set(q["boxes"]) == set(g["nodes"])
    assert {d["id"] for d in cuts(g, q)} == {"join", "room", "main"}
    assert q["gates"]["main"][1] == 0


def test_busy_receiver_hint_reserves_distinct_door_intervals():
    from layout_engine.capacity_refinement import guide_from_capacity

    p, _, _, _ = example(48)
    nodes = {"H": dict(group="back")} | {str(i): dict(group="public") for i in range(9)}
    door = dict(a="H", type="door", level="must", width=1.1, roles=["staff"])
    links = [door | dict(id=k, b=k) for k in nodes if k != "H"]
    links.append(door | dict(id="enter", b="@main", type="interface", face="W"))
    graph = dict(nodes=nodes, relations=links)
    sizes = {k: dict(area=12, cap=40, short=3) for k in nodes}
    sizes["H"] = dict(area=10, cap=100, short=2.4, aspect=20)
    capacity = dict(pitch=7.8, origin=[0, 0], assigned={"H": [(1, 3), (2, 3)]})
    hint, _, _ = guide_from_capacity(p, graph, sizes, {}, capacity)
    x, y, u, v = hint["H"]
    w, h = u - x, v - y
    assert 2*(w+h) >= 9*18 + 34
    assert h >= 34 and min(w, h) >= 26
    assert 1100 <= (w-2)*(h-2) <= 10000
    assert y + 17 <= 240 <= v - 17


def test_frontage_hint_distinguishes_shared_wall_from_second_cut():
    from layout_engine.capacity_refinement import _receiver_hint

    p, _, _, _ = example(48)
    door = dict(a="A", b="H", face="W", type="door", level="must", width=1.1, id="a")
    graph = dict(relations=[door, door | dict(type="wall", id="wall")])
    raw = [120, 100, 168, 126]
    sizes = {"H": dict(area=10, cap=100, short=2.4), "A": dict(area=10, cap=40, short=3)}
    assert _receiver_hint(p, graph, sizes, "H", raw) == raw
    graph["relations"].append(door | dict(id="other"))
    x, y, u, v = _receiver_hint(p, graph, sizes, "H", raw)
    assert v-y >= 28 and (u-x-2)*(v-y-2) <= 10000
    # An unattainable rough estimate must not reject the exact metric model.
    sizes["H"]["cap"] = 11.2
    graph["relations"].extend(door | dict(id=str(i)) for i in range(4))
    assert _receiver_hint(p, graph, sizes, "H", raw) == raw
