"""A port, its span and its area must belong to the same selected pose."""
from layout_engine.branch_pool import fit_pool
from layout_engine.coordination_graph import coordinate
from layout_engine.fit_detail import cuts


def edge(i, a, b):
    return dict(id=i, a=a, b=b, level="must", type="door", width=1.1, roles=["staff"])


def offers():
    def item(width, other):
        if other == "E":
            r = dict(A=[0, 0, width / 2, 3], B=[width / 2, 0, width, 3])
        else:
            r = dict(A=[0, 0, 3, 2.5], B=[0, 2.5, 3, 5])
        ports = dict(w="W", e=other)
        graph = dict(relations=[edge(i, k, "@" + v) | dict(type="interface", face=ports[i])
                                for i, k, v in [("w", "A", "L"), ("e", "B", "R")]])
        return dict(unit="pod", graph=graph, ports=ports,
                    result=dict(status="verified", plan=dict(boxes=r)))
    return [item(0, "W"), item(5.2, "E"), item(6, "E")]


def place(ids, cap=47):
    polygon = dict(exterior=[[0, 0], [15, 0], [15, 8], [0, 8]])
    p = dict(gross=[20, cap], layout_site=dict(units="m", boundary=dict(polygon=polygon),
                                               buildable_areas=[dict(polygon=polygon)]))
    g = dict(nodes={k: dict(group="pod" if k in "AB" else "back") for k in "LABR"},
             relations=[edge("w", "L", "A"), edge("inside", "A", "B"), edge("e", "B", "R")])
    sizes = {k: dict(area=8, short=2, cap=13) for k in "LR"}
    pool = {"pod": [offers()[i] for i in ids]}
    q = coordinate(p, g, sizes, pool, budget=.3, seed=1,
                   retain=dict(L=[10, 10, 40, 50], R=[100, 10, 130, 50]),
                   footprint=("assembly", None, {}))
    return q, g


def test_cheap_or_wrong_face_cannot_make_a_reservation():
    for ids in [[0], [1], [0, 1]]:
        q, _ = place(ids)
        assert q["status"] == "INFEASIBLE" and "boxes" not in q
    q, _ = place([0, 1, 2], 45)
    assert q["status"] == "INFEASIBLE" and "boxes" not in q


def test_larger_compatible_option_survives_prefilter_and_builds_the_doors():
    ids = fit_pool(offers(), [0, 1], [0, 0, 52, 30], 1)
    assert 2 in ids
    q, graph = place(ids)
    assert ids[q["chosen"]["pod"]] == 2
    assert q["occupation"]["accepted"]["occupied_m2"] == 42
    doors = cuts(graph, q)
    assert sorted(d["point"][0] for d in doors) == [4, 7, 10]
    assert {d["id"] for d in doors} == {"w", "inside", "e"}


def test_rotation_receipt_is_tied_to_area_and_contact():
    q, g = place([2, 0, 1])
    witness = q["witness"]["pod"]
    assert witness["slot"] == q["chosen"]["pod"] == 0
    assert witness["area_dm2"] == 1800
    assert witness["ports_dm"] == {"w": ["W", 0, 30, "A"], "e": ["E", 0, 30, "B"]}
    assert witness["dimensions_dm"] == [60, 30] and witness["max_short_dm"] == 30
    assert all(d["roles"] == ["staff"] for d in cuts(g, q))


def test_real_inventory_reopens_provisional_budget_and_filters_unsupported_cells():
    from layout_engine.branch_pool import inventory_budget, budget_pool
    from layout_engine.floor_policy import lattice_floor, member_floor

    row = offers()
    large = offers()[-1]
    large["result"]["plan"]["boxes"] = {"A": [0, 0, 17, 17], "B": [17, 0, 20, 17]}
    row.append(large)
    coarse = dict(occupation=dict(axis_ceiling_m2=38,
                                  accepted=dict(by_node_m2=dict(L=12, R=12, pod=10))))
    sizes = {k: dict(area=5.01, short=2) for k in "AB"}
    manifest, report = inventory_budget({"pod": ["A", "B"]}, sizes, {"pod": row}, coarse, 8)
    assert report["fixed_trunk_lattice_gap_m2"] < 0
    assert report["fixed_trunk_inventory_gap_m2"] == 1 and report["reallocate"]
    assert report["unsupported"]["pod"][0]["member"] == "A"
    assert 3 not in manifest["pod"]
    assert 2 in budget_pool(row, [], [0, 0, 52, 30], 0, manifest["pod"])
    assert lattice_floor(sizes["A"]) >= member_floor(sizes["A"])
    assert lattice_floor(dict(area=10.01, short=3)) > member_floor(dict(area=10.01, short=3))
