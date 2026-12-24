"""Topology decisions survive materialisation and independent measurement."""

from copy import deepcopy

import pytest
from shapely import Polygon, box, union_all

from experiments.campus.run import frozen
from layout_engine.boundaries import enclosure
from layout_engine.gardens import exposure
from layout_engine.packing import Conflict
from layout_engine.ranges import sections
from layout_engine.site import anchors
from layout_engine.validation import measure
from layout_engine.weave import detail
from tools.campus import advice, gate_services


def concept(p, gaps):
    units = list(p["services"])
    cuts = {5: [0, 2, 5, 7, 9, 13], 2: [0, 3, 9]}.get(
        len(gaps), [round(i * len(units) / len(gaps)) for i in range(len(gaps) + 1)]
    )
    return dict(
        lobby=50,
        wings=[],
        bands=[
            dict(
                centre="none",
                axis=50,
                load="both",
                units=units[cuts[i] : cuts[i + 1]],
                gap=g,
                gardens=[dict(name="检验采光", axis=95)] if g else [],
            )
            for i, g in enumerate(gaps)
        ],
    )


def intent(p, a):
    rows, joins, wings = sections(p, a, advice(p))
    return dict(
        sections=rows,
        joins=joins,
        rays=wings,
        to={k: v[0] for k, v in gate_services(p).items() if k != "main"},
        groups=[],
        direct=[],
        **{k: k for k in anchors(p)}
    )


def test_order_and_demand():
    p = frozen("L")
    a = concept(p, [0, 10, 10, 10, 10, 10])
    a["bands"][2]["gardens"] = [dict(name="内庭", axis=10), dict(name="光庭", axis=90)]
    a["bands"][3]["centre"] = "sky"
    a["wings"] = [dict(edge="back", axis=80, units=a["bands"][-1]["units"][-2:])]
    a["bands"][-1]["units"] = a["bands"][-1]["units"][:-2]
    o = intent(p, a)
    assert len(o["joins"][1]["nodes"]) == 3
    assert "@sky3" in o["sections"][3]["parts"]
    assert o["rays"][0]["units"] == ["AB", "AC"]
    assert [k for row in o["sections"] for g in row["parts"] if isinstance(g, list) for k in g] == list(
        p["services"]
    )[:-2]
    a["bands"][-1]["units"].append("AB")
    with pytest.raises(Conflict):
        intent(p, a)


@pytest.fixture(scope="module")
def ring():
    p = frozen("M")
    o = intent(p, concept(p, [0, 8, 0, 0, 0]))
    return p, o, detail(p, o, dict(depth=6.2, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1))


def test_reserved_void_and_routes(ring):
    p, o, plan = ring
    result = measure(p, o, plan)
    assert result["errors"] == []
    assert result["reachable"] == len(p["trips"])
    assert exposure(plan)["cycles"] == 1
    assert enclosure(plan)["axis_holes"] == 0
    shape = union_all([box(*r) for r in plan["boxes"].values()])
    assert len(shape.interiors) == 1
    assert Polygon(plan["courts"][0]["outline"]).equals(Polygon(shape.interiors[0]))


def test_cannot_relabel_or_ignore_residual_hole(ring):
    p, o, original = ring
    plan = deepcopy(original)
    for pt in plan["courts"][0]["outline"]:
        pt[0] += 0.2
    assert "court boundary mismatch" in measure(p, o, plan)["errors"]
    plan["courts"] = []
    assert "unassigned enclosed void" in measure(p, o, plan)["errors"]
    assert enclosure(plan)["axis_holes"] == 1


def test_missing_bridge_or_room(ring):
    p, o, original = ring
    plan = deepcopy(original)
    plan["doors"].remove(next(d for d in plan["doors"] if d["kind"] == "open" and "$link" in d["b"]))
    assert "lost open link" in measure(p, o, plan)["errors"]
    plan = deepcopy(original)
    del plan["access"][next(iter(p["rooms"]))]
    assert "room or department drift" in measure(p, o, plan)["errors"]


def test_small_site_has_no_compulsory_void():
    p = frozen("S")
    o = intent(p, concept(p, [0, 0]))
    plan = detail(p, o, dict(depth=4.8, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1))
    assert measure(p, o, plan)["errors"] == []
    assert not plan["courts"]
    assert plan["entries"]["main"]["space"] == "$hall"


def test_unusable_span_returns_actionable_feedback():
    from tools.weave import arrange
    from tools.group_brief import BRIEF
    from core.tools import ToolError

    p = frozen("S")
    with pytest.raises(ToolError, match="纵向超限"):
        arrange(
            concept(p, [0, 24, 24]) | dict(brief_revision=1),
            lambda keys: {key: (1, dict(problem=p, engine="independent", sources={})) for key in keys},
        )


def test_alternate_gate_face_does_not_split_another_roles_landing():
    from layout_engine.portals import arrival_span

    p = frozen("L")
    o = dict(targets={"staff": "clinical", "logistics": "shared", "waste": "shared"})
    assert arrival_span(o, "staff", "shared", 0, 8, 1, p) == (0, 8)
    assert arrival_span(o, "waste", "shared", 0, 8, 1, p) != (0, 8)


def test_band_limits_do_not_reassign_a_department():
    from tools.weave import sizing_advice

    p = frozen("S")
    a = concept(p, [0])
    with pytest.raises(Conflict, match="面宽下界"):
        sections(p, a, sizing_advice(p))
    a = concept(p, [0, 0])
    o = intent(p, a)
    for spec, row in zip(a["bands"], o["sections"], strict=True):
        assert spec["units"] == [s for part in row["parts"] if isinstance(part, list) for s in part]


def test_authored_crossing_and_invalid_coincidence():
    p = frozen("M")
    a = concept(p, [0, 8, 0, 0, 0])
    a["bands"][1]["gardens"][0]["axis"] = 50
    with pytest.raises(Conflict, match="不能重合"):
        intent(p, a)
