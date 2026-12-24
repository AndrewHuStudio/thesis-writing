"""Commission-only tests. No historic geometry or credentials."""

from copy import deepcopy
import pytest
from tools.brief09 import prescribe, vocabulary, journeys
from tools.care09 import interfaces
from core.tools import ToolError
from layout_engine.brief_grid import minimum
from agents.brief_design import organize
from tools.group_brief import BRIEF, PROJECT


def draft(large):
    p = dict(
        gross=[100, 300],
        commission09=dict(
            beds=800 if large else 0,
            functions="CT" if large else "社区",
            specialties=["内科"] if large else ["全科"],
        ),
    )
    _, req = vocabulary(p)
    rows = [k + " 1 11 17 1" for k in req + ["综合候诊"]]
    return p, dict(
        rows=rows,
        peak_hour=22,
        dwell_minutes=4,
        journeys=["挂号收费 综合候诊 " + p["commission09"]["specialties"][0] + "诊室"],
    )


def test_soft_proposal_keeps_all_instances_and_workflows():
    p, a = draft(True)
    r, b = prescribe(a, p)
    assert sum(v["area"] for v in r.values()) > p["gross"][1]
    assert {x["gate"] for x in journeys(a, r, b)} == {"main", "staff", "logistics", "waste"}
    assert len([q for q in interfaces(dict(rooms=r)) if q["kind"] == "operation"]) == 2
    for k, v in r.items():
        assert minimum(v)[0] == minimum(v | dict(range_m2=[200, 300]))[0]


def test_reject_machine_without_control():
    p, a = draft(True)
    a["rows"] = [u.replace("CT机房 1 ", "CT机房 2 ") for u in a["rows"]]
    with pytest.raises(ToolError, match="一机一控"):
        prescribe(a, p)


def test_clinic_model():
    p, a = draft(False)
    r, b = prescribe(a, p)
    assert all(k in b for k in ["治疗", "处置", "全科诊室", "慢病随访"])
    assert all(minimum(r[b[k][0]])[0] >= 10 for k in ("治疗", "处置"))
    assert not set(b) & {"CT机房", "客梯", "取药"}
    assert all(q["activity"] != "检验" for q in r.values())


def test_collects_input_errors_before_publication():
    p, a = draft(True)
    a["rows"] += ["门厅 1 90 130 20", "未知 1 0 0 1"]
    a["journeys"] = ["门厅 挂号收费 检验"]
    with pytest.raises(ToolError) as e:
        prescribe(a, p)
    assert all(x in str(e.value) for x in ["门厅", "未知", "检验", "零面积"])


def test_endpoint_substitution_denied(monkeypatch):
    monkeypatch.setattr("agents.brief_design.candidates", lambda b: {"P1": ["A", "B", 1]})
    b = dict(engine="independent", sources={PROJECT: 1})
    with pytest.raises(ToolError, match="原端点"):
        organize(
            dict(brief_revision=1, review=[dict(id="P1", a="A", b="C")]),
            lambda keys: {k: {PROJECT: (1, {}), BRIEF: (1, b)}[k] for k in keys},
            prior={},
        )


@pytest.mark.parametrize("area,short", [(100, 10), (109, 10), (1304, 21), (20001, 34)])
def test_integer_clear_area_hull(area, short):
    from math import ceil
    from layout_engine.metric09 import hull

    sides = hull(area, short)
    for x in range(short, ceil(area / short) + 3):
        lo = max(short, ceil(area / x))
        for y in (lo, lo - 1):
            allowed = y >= short and all((y - b) * (u - a) >= (x - a) * (v - b) for (a, b), (u, v) in sides)
            assert allowed == (x * y >= area and y >= short)


def test_lateral_gate_rounding(monkeypatch):
    from layout_engine import brief_grid
    from ortools.sat.python import cp_model as cp

    monkeypatch.setattr(
        brief_grid, "anchors", lambda p: {"main": [0, 40], "waste": [89.42, 0], "logistics": [59.04, 0]}
    )
    monkeypatch.setattr(brief_grid, "approach_face", lambda p, k: 0 if k == "main" else 1)
    m = cp.CpModel()
    xy = m.new_int_var(0, 1000, "portal")
    brief_grid.controls(
        m,
        {"lobby": [300, 350, 465, 430], "back": [810, 100, 920, 155]},
        dict(commission09=dict(beds=300)),
        {},
        {"gate/main": (400, "lobby", 0), "gate/logistics": (xy, "unit", 1), "gate/waste": (901, "back", 1)},
    )
    m.minimize(xy)
    solver = cp.CpSolver()
    assert solver.solve(m) == cp.OPTIMAL
    assert solver.value(xy) == 416


@pytest.mark.parametrize("axis,sign", [(0, 1), (0, -1), (1, 1), (1, -1)])
def test_repartition_exact_cover(axis, sign):
    from experiments.campus.workcell09 import distribute
    from shapely import box, union_all

    keys = ["A", "B", "C"]
    p = dict(rooms={k: dict(area=a) for k, a in zip(keys, [17, 22, 22])})
    sizes = {k: dict(short=3.1, area=12.16) for k in keys}
    rect = [0, 0, 82, 82]
    rect[axis + 2] = 162
    both = [(axis, 0, 0, 17), (axis, 162, 0, 82)]
    if sign < 0:
        both = [(axis, 162, 0, 17), (axis, 0, 0, 82)]
    rooms, branch = distribute(p, rect, [dict(b=k) for k in keys], both, sizes, 1)
    parts = [box(*v) for v in [*rooms.values(), branch]]
    envelope = box(*(v / 10 for v in rect))
    assert union_all(parts).equals(envelope)
    assert sum(t.area for t in parts) == pytest.approx(envelope.area)
    assert rooms["A"][axis + (2 if sign < 0 else 0)] == both[0][1] / 10


def test_proposal_cannot_be_published(monkeypatch):
    from agents import brief_design
    from tools.group_brief import STUDY, ORG

    trial = dict(sources={ORG: 1}, intent=dict(proposal={"requires_topology_confirmation": True}))
    monkeypatch.setattr(
        brief_design, "current", lambda read, key, rev: trial if key == STUDY else dict(intent={})
    )
    with pytest.raises(ToolError, match="Topology"):
        brief_design.choose(dict(study_revision=1), None)


def test_staff_through_lobby_is_not_an_independent_delivery_path():
    from layout_engine.clinical09 import concerns

    p = dict(
        rooms={
            k: dict(activity=activity, range_m2=[4, 12]) for k, activity in [("x", "采血"), ("z", "标本接收")]
        }
    )
    g = dict(nodes={k: dict(group=gr, transit=True) for k, gr in [("front", "public"), ("back", "back")]})
    links = [["x", "front"], ["front", "z"]]
    t = dict(errors=[], plan=dict(boxes={}), check=dict(access=dict(staff=links), areas=dict(x=8, z=7)))
    assert concerns(p, dict(graph=g), t)[0]["path"] == ["x", "front", "z"]
    links.extend([["x", "back"], ["back", "z"]])
    assert not concerns(p, dict(graph=g), t)


def test_explicit_direct_links_are_not_recompiled():
    from experiments.campus.workcell09 import bridges

    p = dict(rooms={k: dict(service="A", kind="treatment") for k in "XY"})
    edges = [
        dict(
            a="in",
            b=k,
            type="door",
            level="must",
            roles=["patient", "staff"],
            source="topology",
            basis="功能组接入策略及角色权限",
        )
        for k in "XY"
    ]
    edges.append(dict(a="out", b="X", type="door", level="must", roles=["waste"]))
    boxes = dict(X=[1, 1, 5, 10], Y=[7, 1, 10, 8], out=[0, 0, 5, 1], **{"in": [0, 10, 7, 12]})
    assert len(list(bridges(p, dict(relations=edges), boxes))) == 1
    edges[0].update(requirements=["direct"])
    assert not list(bridges(p, dict(relations=edges), boxes))
