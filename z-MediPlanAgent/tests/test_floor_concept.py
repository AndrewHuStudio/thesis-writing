from tools.traffic_draft import access_issues, blank, apply_line


import networkx as nx
import pytest
from core.tools import ToolError
from experiments.campus.run import frozen
from experiments.campus.whole_intent import commission
from experiments.campus.staff_revision import revise
from experiments.campus.concept_cases import case
from layout_engine.floor_concept import compile_mass, front, massing, resolve, failures
from layout_engine.patient_access import missing
from tools.floor_input import checked_graph
from tools.clinical import conditions
from tools.organization_examples import extract


def test_patient_exam_access_without_itinerary():
    brief = dict(
        sources={},
        problem=dict(
            rooms={
                "G04": dict(name="DR机房", service="G"),
                "G07": dict(name="超声2", service="G"),
                "G03": dict(name="CT控制", service="G"),
            },
            trips=[],
        ),
        clinical=dict(rooms={}, requirements=[]),
    )
    draft = blank(brief, 1)
    for line in ("hub X public 20 40 3 影像", "gate main X", "X work G03 G04 G07"):
        apply_line(draft, line, {})
    assert set(access_issues(draft, brief, local=True)) == {"G04", "G07"}
    apply_line(draft, "set R2 X patient G04", {})
    assert set(access_issues(draft, brief, local=True)) == {"G07"}


@pytest.fixture
def base():
    p = frozen("M")
    g, s = revise(*commission(p, True))
    b = dict(problem=p, clinical=conditions(p, [], "capacity") | dict(requirements=[]))
    return dict(graph=g, sizes=s, brief=b)


def test_windows_are_terminals_even_when_not_stops():
    net = nx.Graph([("@main", "P"), ("P", "Q")])
    assert missing(dict(rooms={}), net, {"P"}, [("Q", "A04")]) == ["$A04"]
    assert not missing(dict(rooms={}), net, {"P", "Q"}, [("Q", "A04")])
    assert "$A04" not in net


def test_direct_staff_access_does_not_satisfy_patient_use(base):
    for e in base["graph"]["relations"]:
        if e["type"] == "door" and e["b"] == "G07":
            e["roles"] = ["staff"]
    with pytest.raises(ToolError, match="patient access G07"):
        checked_graph(base["brief"], base["graph"], base["sizes"])


def test_macro_has_no_consulting_doors_and_rejects_foreign_catchment(base):
    d = case(base, "compact")
    g, s, c = d["graph"], d["sizes"], d["concept"]
    macro, spans, groups = compile_mass(g, s, c)
    assert "B02" not in macro["nodes"] and "B02" in groups["B"]
    assert "hall" in spans and "B" in spans
    assert not any(e["type"] == "door" and e["b"] == "B02" for e in g["relations"])
    c["catchments"]["waste"].append("B")
    with pytest.raises(ValueError, match="unserved"):
        compile_mass(g, s, c)


def test_choices_follow_frontage_and_can_be_reversed(base):
    d = case(base, "compact")
    g, s, c = d["graph"], d["sizes"], d["concept"]
    c["alternatives"] = c["alternatives"][:1]
    guide = {"B": [0, 0, 200, 100], "clinic": [200, 0, 250, 100]}
    assert "E" in front(g, "B", guide).values()
    graph, specs, options = resolve(g, s, c, guide, {"B": []}, 0)
    assert options["B"] == "gallery" and "B_exam" in specs and "B_exam" not in s
    assert any(e["a"] == "B_exam" and e["b"] == "B02" for e in graph["relations"])
    assert resolve(g, s, c, guide, {"B": []}, 1)[2]["B"] == "direct"
    guide["clinic"] = [0, 100, 200, 150]
    assert resolve(g, s, c, guide, {"B": []}, 0)[2]["B"] == "direct"


def test_unplanned_court_is_not_admitted():
    plan = dict(reference_pitch=9, courts=[dict(outline=[])])
    c = dict(pitch=9, orientation={})
    assert list(failures(c, plan, {})) == ["unplanned or missing court"]


def test_repeating_macro_is_deterministic():
    p = frozen("M")
    g = dict(
        version="traffic/1",
        nodes={"h": dict(name="大厅", group="public", kind="traffic")},
        relations=[
            dict(
                id="g",
                type="interface",
                a="h",
                b="@main",
                width=3,
                source="brief",
                basis="test",
                roles=["patient", "staff"],
                level="must",
                face="W",
            )
        ],
    )
    c = dict(
        version="building/1",
        outline="compact",
        hierarchy={"h": 0},
        pitch=9,
        near=[],
        orientation={},
        catchments={"main": ["h"]},
        clear_span=["h"],
    )
    sizes = {"h": dict(area=200, cap=280, aspect=3, short=8)}
    result = [massing(p, g, sizes, c, 23, 0.3)[0] for _ in range(2)]
    assert result[0]["state"] == result[1]["state"]
    x, y, u, v = result[0]["boxes"]["h"]
    assert min(u - x, v - y) <= 9.4 + 1e-6


@pytest.mark.parametrize("index,branches,cycles", [("02", 1, 0), ("06", 2, 1), ("09", 3, 1)])
def test_case_priors_are_observed_subgraphs(index, branches, cycles):
    factors = extract(index)
    assert (factors["branches"], factors["cycles"]) == (branches, cycles)
    assert factors["nearest_core"]


def test_public_controls_cannot_target_a_department(base):
    d = case(base, "compact")
    d["concept"]["clear_span"].append("B")
    with pytest.raises(ValueError, match="invalid public"):
        compile_mass(d["graph"], d["sizes"], d["concept"])


def test_real_tool_schema_and_cases_are_separate_from_frequency():
    from tools.group_brief import BRIEF
    from experiments.campus.concept_handoff import projection, registered

    class Reader:
        def read(self, keys):
            entry = dict(
                engine="independent", sources={}, prediction=dict(model="Frequency", status="test", candidates=[])
            )
            return {key: (1, entry) for key in keys if key == BRIEF}

    p = projection()
    assert len(p["rooms"]) == 14
    tasks = registered(p, Reader())
    consult, _, issue = tasks["topology"]
    result = consult.run(dict(brief_revision=1))
    assert result["candidates"] == {}
    assert "case_review" in issue.parameters["required"]
    assert "concept" in issue.parameters["required"]
    cards = result["organization_examples"]
    assert [x["hall_branches"] for x in cards] == [1, 2, 3]
    assert all(x["entrance_path"] and x["nearest_core"] for x in cards)
    assert "S066" in cards[1]["spaces"] and cards[1]["public_cycles"] == 1
    assert "nearest_landscape_px" in cards[0]["spaces"]["S259"]
