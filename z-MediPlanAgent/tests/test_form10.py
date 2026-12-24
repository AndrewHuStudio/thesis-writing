"""Small synthetic shape checks, independent of the campaign database."""

from copy import deepcopy
from ortools.sat.python import cp_model as cp
import networkx as nx
import pytest
from layout_engine.form_intent import formulate, public_network
from layout_engine.floor_concept import structural_limits, failures


def problem():
    nodes = {k: dict(kind="traffic", group="public", name=k, transit=True) for k in "ABC"}
    nodes.update({k: dict(kind="room", group="P" + k, name=k) for k in ("E", "F")})
    links = []
    for a, b in [("A", "@main"), ("A", "B"), ("B", "C"), ("C", "E"), ("C", "F")]:
        links.append(
            dict(
                id=a + b,
                a=a,
                b=b,
                type="interface" if b.startswith("@") else "door",
                width=1.5,
                roles=["patient"],
                level="must",
                source="test",
                basis="test",
            )
        )
    g = dict(nodes=nodes, relations=links, version="traffic/1")
    c = dict(
        version="building/1",
        outline="compact",
        pitch=8,
        clear_span=[],
        orientation={},
        min_length={},
        near=[],
        hierarchy={"A": 0, "B": 1, "C": 2},
        catchments={"main": ["A", "C"]},
    )
    return dict(
        graph=g,
        concept=c,
        sizes={k: dict(area=9, short=3, service="out") for k in nodes},
        effective={"gross": [400, 650]},
        preference={},
    )


def loop():
    return dict(
        passages={"D": dict(name="return", short=3, rank=2)},
        connections=[["C", "D"], ["D", "A"]],
        court={"fronts": list("ABCD"), "min": 7.6, "max": 13},
    )


def test_without_reparenting():
    d = problem()
    saved = deepcopy(d)
    x = formulate(d, loop())
    assert d == saved
    assert len(list(nx.all_simple_paths(public_network(x["graph"]), "A", "C"))) == 2
    assert x["concept"]["form"]["fronts"]["C"] == ["PE", "PF"]
    assert x["graph"]["relations"][:5] == saved["graph"]["relations"]


def test_no_implicit_or_staff_only_court():
    d = problem()
    with pytest.raises(ValueError):
        formulate(d, loop() | dict(connections=[["D", "A"]]))
    d["graph"]["relations"][1]["roles"] = ["staff"]
    with pytest.raises(ValueError):
        formulate(d, loop())


def test_secondary_pods_and_reference_bays_at_both_scales():
    x = formulate(
        problem(),
        dict(bands=[["C", ["out"], 1, 1]], depth={"C": [1, 1]}, spans={"B": 0.5}, axes={"C": [0, 2]}),
    )
    c = x["concept"]
    for prefix in ("P", ""):
        r = {
            "A": [0, 0, 40, 70],
            "B": [40, 0, 80, 60],
            "C": [80, 0, 240, 40],
            prefix + "E": [80, 40, 120, 80],
            prefix + "F": [120, 40, 160, 80],
        }

        def status():
            m = cp.CpModel()
            structural_limits(m, {k: [m.new_constant(z) for z in a] for k, a in r.items()}, c)
            return cp.CpSolver().solve(m)

        assert status() == cp.OPTIMAL
        r[prefix + "F"][3] = 121
        assert status() == cp.INFEASIBLE
        r[prefix + "F"][3] = 80
        r["B"][2] = 81
        assert status() == cp.INFEASIBLE


def test_independent_final_review_rejects_lost_opening_and_shrunken_court():
    x = formulate(problem(), loop())
    c = x["concept"]
    g = x["graph"]
    plan = dict(
        reference_pitch=8,
        boxes=dict(A=[0, 0, 4, 16], B=[4, 12, 16, 16], C=[12, 0, 16, 12], D=[4, 0, 12, 4]),
        courts=[dict(outline=[[4, 4], [12, 4], [12, 12], [4, 12]])],
        doors=[dict(a=a, b=b, roles=["patient"], kind="door") for a, b in public_network(g).edges()],
    )
    assert not list(failures(c, plan, g))
    plan["doors"][-1]["roles"] = ["staff"]
    assert any("public connection" in e for e in failures(c, plan, g))
    plan["courts"][0]["outline"] = [[4, 4], [11, 4], [11, 12], [4, 12]]
    assert "court size" in list(failures(c, plan, g))
