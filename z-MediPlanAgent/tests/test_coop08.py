"""Negative cases for explicit circulation and the distinction between handoff and use."""

from copy import deepcopy
from tools.campus_patterns import preferences, cases
from layout_engine.joint_search import arrival, diagnostic


def test_forecourt_is_not_a_length_cap_on_public_routes():
    c = dict(pitch=8, frontage=dict(choice="forecourt", face=0), hierarchy={"entry": 0})
    plan = dict(
        doors=[dict(b="@main", a="entry", point=[42, 8])],
        boxes=dict(entry=[42, 5, 49, 11], upper=[6, 12, 43, 22]),
    )
    assert not arrival(plan, c)["review"]
    plan["boxes"]["lower"] = [0, 0, 42, 4]
    assert set(arrival(plan, c)["review"]) == {"upper", "lower"}
    plan["boxes"]["lower"] = [0, -12, 42, -3]
    assert not arrival(plan, c)["review"]


def test_frequency_is_bounded_and_reject_never_reenters():
    b = dict(prediction=dict(candidates=[dict(from_id="A", to_id=str(j), logit=j) for j in range(10)]))
    i = dict(
        review=[
            dict(id="P" + str(j), action="reject" if j == 10 else "prefer", reason="unit") for j in range(1, 11)
        ]
    )
    before = deepcopy(i)
    on, off = preferences(i, b), preferences(i, b, False)
    assert len(on) == len(off) == 6
    assert on[0]["id"] == "P9" and off[0]["id"] == "P1"
    assert all(e["id"] != "P10" for e in on + off)
    assert on[0]["frontage_weight"] > off[0]["frontage_weight"]
    assert i == before


def test_conflict_is_not_a_no_solution_certificate():
    d = dict(graph=dict(nodes={}, relations=[]))
    row = diagnostic(dict(coarse=dict(status="UNKNOWN"), events=[]), d, ["macro", "UNKNOWN"])
    assert row["macro"] == "UNKNOWN" and "限时" in row["advice"]
    local = diagnostic(
        dict(
            coarse=dict(status="FEASIBLE"), events=[], locals={"pod": {"status": ["UNKNOWN"], "rooms": ["G02"]}}
        ),
        d,
        ["local options exhausted"],
    )
    assert local["local_members"] == {"pod": ["G02"]}


def test_no_equipment_invented():
    assert not cases({"rooms": {"A": {"name": "综合候诊"}}})
    p = {"rooms": {"a": {"name": "CT控制"}, "b": {"name": "CT机房"}}}
    assert cases(p)[0]["kind"] == "operation"


def test_clinical_service_requires_more_than_routing():
    from tools.coordinated_units import service_conflicts

    def link(a, b, t):
        return dict(a=a, b=b, id=a + b, type=t, level="must", roles=["patient"])

    g = dict(
        nodes={"w": {}, "r": {}, "h": {"transit": True}},
        relations=[link("h", "w", "door"), link("h", "r", "door"), link("w", "r", "serves")],
    )
    assert [r["id"] for r in service_conflicts(g)] == ["wr"]
    g["nodes"]["w"]["transit"] = True
    assert not list(service_conflicts(g))
    g["nodes"]["w"]["transit"] = False
    g["relations"].append(link("w", "r", "window"))
    assert not list(service_conflicts(g))
    g["relations"].pop()
    g["relations"][-1]["level"] = "prefer"
    assert not list(service_conflicts(g))
