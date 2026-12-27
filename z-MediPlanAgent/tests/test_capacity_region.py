"""A hole in a local union cannot become a verified rigid regional pose."""
from layout_engine.regional_portfolio import solve_portfolios


def test_closed_cavity_keeps_original_rooms_movable():
    poly = dict(exterior=[[0, 0], [50, 0], [50, 50], [0, 50]])
    p = dict(gross=[10, 500], layout_site=dict(units="m", boundary=dict(polygon=poly),
                                              entrance_anchors=[], buildable_areas=[dict(polygon=poly)]))
    # One three-room U and a fourth room joined across both open ends.
    g = dict(nodes={k: dict(group="u" if k != "D" else "v") for k in "ABCD"}, relations=[])
    for a, b in zip("ABCD", "BCDA"):
        g["relations"].append(dict(a=a, b=b, id=a+b, type="door", level="must", roles=["staff"], width=1.1))
    cells = {"A": [0, 3, 3, 9], "B": [0, 0, 10, 3], "C": [7, 3, 10, 9]}
    def offer(unit, boxes, face):
        edges = []
        for e in (g["relations"][2],g["relations"][3]):
            a, b = (e["a"], e["b"]) if e["a"] in boxes else (e["b"], e["a"])
            edges.append(e | dict(a=a,b="@"+b,type="interface"))
        return dict(unit=unit,graph=dict(relations=edges),ports={"CD":face,"DA":face},
                    result=dict(status="verified",plan=dict(boxes=boxes)))

    pool = {"u": [offer("u",cells,"N")], "v": [offer("v", {"D": [0,0,10,3]}, "S")]}
    sizes = {k: dict(area=12, short=2.4, cap=40) for k in g["nodes"]}
    res = solve_portfolios(p,g,sizes,{"u":list("ABC"),"v":["D"]},pool,{},
                           dict(solver_mode="site-capacity/1",pitch=7.8),lambda m,r:None,
                           seed=4,budget=1,skeleton_budget=.3)
    part = res["partition"]
    local = part["local"][0]
    assert set(local["witness"]["boxes"])==set("ABCD")
    assert local["offer"] is None
    assert part["verified_regions"]==0
    assert set(part["port_compatibility"]["domains"])=={"u","v"}


def test_waiting_area_and_branch_share_movable_grid():
    from layout_engine.regional_portfolio import local_portfolio

    nodes = {"W": dict(kind="waiting", group="wait"),
             "C": dict(kind="traffic", group="clinic"), "A": dict(kind="room", group="clinic")}
    link = dict(id="link", a="W", b="C", type="open", level="must", width=1.8, roles=["patient"])
    access = link | dict(id="consult", a="C", b="A", type="door", width=1.1)
    graph = dict(nodes=nodes, relations=[link, access])
    offer = dict(unit="clinic", graph=dict(relations=[link | dict(a="C", b="@W", type="interface")]),
                 ports={"link":"W"}, result=dict(status="verified", plan=dict(
                     boxes={"C":[0,0,7.8,3.4], "A":[0,3.4,7.8,7.8]})))
    sizes = {"C":dict(area=16, short=3, cap=34), "A":dict(area=24, short=3, cap=38),
             "W":dict(area=20, short=3.9, cap=120, programme_target=38)}
    region = dict(id="one", units=["wait","clinic"], members=list(nodes), reference_pitch=7.8)
    row = local_portfolio(graph, sizes, region, {"clinic":[offer]}, {"wait":"W"}, budget=.32, seed=17)
    plan = row["witness"]["boxes"]
    assert set(plan)==set(nodes)
    x,y,u,v = plan["W"]
    assert abs((u-x-.2)*(v-y-.2)-38) <= 4
    assert min(u-x,v-y) >= 4.4-1e-6
    from layout_engine.fit_detail import cuts
    assert {door["id"] for door in cuts(graph, row["witness"])} == {"link","consult"}
