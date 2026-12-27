"""The analyst obligation and the traffic edge must agree on actual permissions."""

import pytest

from core.tools import ToolError
from tools.traffic_draft import access_issues, apply_line, blank, compile_graph
from tools.traffic_intent import bind_brief


def appointment(*commands, mode="work", level="must"):
    rooms = {k: dict(kind="consultation", service="IM", zone="Z02", name=k) for k in ("A", "B")}
    brief = dict(sources={}, problem=dict(rooms=rooms, trips=[]),
                 clinical=dict(rooms=rooms, requirements=[]))
    if mode:
        brief["clinical"]["requirements"].append(
            dict(mode=mode, a="A", b="B", users=["staff"], level=level, source="brief", reason="test")
        )
    draft = blank(brief, 1)
    for line in commands:
        apply_line(draft, line, dict(decision="test"))
    return draft, brief


@pytest.mark.parametrize("mode", ["wall", "near", "work_contact", "transfer", "window"])
def test_unsupported_analyst_mode_cannot_silently_create_optional_door(mode):
    draft, brief = appointment(mode=mode, level="prefer")
    graph, _ = compile_graph(draft, brief, local=True)
    with pytest.raises(ToolError, match=mode):
        bind_brief(graph, brief)
    assert not graph["relations"]


def test_untyped_work_contact_cannot_bind_to_existing_door_in_draft():
    draft, brief = appointment("A work B", mode="work_contact")
    with pytest.raises(ToolError, match="work_contact"):
        compile_graph(draft, brief, local=True)


@pytest.mark.parametrize("offered", ["patient", "disposal", "supply"])
def test_role_overlap_cannot_substitute_for_staff_only_work_door(offered):
    draft, brief = appointment(f"A {offered} B")
    graph, _ = compile_graph(draft, brief, local=True)
    with pytest.raises(ToolError, match="work"):
        bind_brief(graph, brief)


def test_explicit_work_door_allows_only_staff():
    draft, brief = appointment("A work B")
    graph, _ = compile_graph(draft, brief, local=True)
    bind_brief(graph, brief)
    edge, = graph["relations"]
    assert (edge["type"], edge["level"], edge["roles"]) == ("door", "must", ["staff"])
    assert edge["requirements"] == brief["clinical"]["requirements"]


def test_wall_and_proximity_do_not_give_access_from_staff_gate():
    draft, brief = appointment("hub W back 10 20 2.4 工作廊", "gate staff W", "W work A",
                               "W wall B", "W near B", mode=None)
    graph, _ = compile_graph(draft, brief, local=True)
    bind_brief(graph, brief)
    assert {e["type"] for e in graph["relations"] if e["b"] == "B"} == {"wall", "near"}
    assert any(item.startswith("staff") for item in access_issues(draft, brief, local=True)["B"])


def test_direct_binding_cannot_satisfy_required_work_door_with_preference():
    draft, brief = appointment("prefer A work B")
    graph, _ = compile_graph(draft, brief | dict(clinical=brief["clinical"] | dict(requirements=[])), local=True)
    with pytest.raises(ToolError, match="work"):
        bind_brief(graph, brief)
