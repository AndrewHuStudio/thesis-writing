"""Check registered permissions and validated design revisions without a model."""
from test_runtime import ToolCheck, runtime_for

from pathlib import Path
from tempfile import TemporaryDirectory
from core.store import Store
from mediplan import mediplan, graph_config
from tools.group_design import handoff
from ground_fixture import sample, project


def test_design_and_explicit_edit():
    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "project.sqlite3")
        store.seed({"project": project()})
        runtime = runtime_for(store)
        lead = ToolCheck(runtime, "lead", "ground_delivery", operation="design")
        assert "reviewer" not in lead.tools()["delegate"].parameters["properties"]["agent"]["enum"]
        org = sample() | dict(entries={}, secondary=[])
        controls = [dict(order=["0", "1", "4", "2", "3", "5"], breadth=43, link=2.8,
                         depth=4.8, pitch=7.5, weight=2)]

        def publish(check, name, expected, **fields):
            tools = check.tools()
            assert "measure_floor_layout" not in tools
            assert tools[name].parameters["properties"]["expected_revision"]["const"] == expected
            check.accepted(name, expected_revision=expected, decision="test", **fields)

        analyst = ToolCheck(runtime, "analyst", "requirements", operation="program")
        publish(analyst, "program_ground_floor", 0, project_revision=1,
                waiting={"全科": 16, "儿科": 14}, areas={}, predict=False, sharing="test")
        analyst.completion()
        topology = ToolCheck(runtime, "topology", "topology", operation="organize", brief_revision=1)
        publish(topology, "organize_ground_floor", 0, brief_revision=1, intent=org)
        topology.completion()

        def check_layout(revision):
            layout = ToolCheck(runtime, "layout", "layout", operation="compose", organization_revision=1)
            assert "select_ground_floor" not in layout.tools()
            publish(layout, "study_ground_floor", revision, organization_revision=1,
                    edit_revision=revision, controls=controls)
            publish(layout, "select_ground_floor", revision, study_revision=revision+1, candidate=1)
            layout.completion()
            return layout.state["evidence"]

        lead.state["evidence"] = analyst.state["evidence"] + topology.state["evidence"] + check_layout(0)
        lead.completion()
        first = handoff(store)
        assert first["floor_revision"] == 1 and "review" not in first
        assert first["check"]["reachable"] == 69
        edit = ToolCheck(runtime, "topology", "topology", operation="edit", floor_revision=1)
        publish(edit, "redesign_arrival", 0, floor_revision=1,
                replacement=org["groups"][0], direct=[["R029", "H049"]])
        edit.completion()
        revised = ToolCheck(runtime, "lead", "ground_delivery", operation="revise")
        revised.state["evidence"] = edit.state["evidence"] + check_layout(1)
        revised.completion()
        second = handoff(store)
        assert second["floor_revision"] == 2 and "review" not in second
        assert second["floor"]["change"]["base"] == 1
        assert "report" not in second["floor"]["change"]
        # An unselected proposal must not inherit a previously completed Lead acceptance.
        from core.completion import CompletionContext
        from agents.group_design import completion

        def pending(keys):
            records = store.read(keys)
            if "group_edit" in keys:
                records["group_edit"] = (2, dict(base=2))
            return records

        evidence = revised.state["evidence"] + [
            dict(
                agent="topology",
                tool="redesign_arrival",
                receipt={"ok": True},
                artifact=dict(key="group_edit", revision=2),
            )
        ]
        assert (
            "Pending edit"
            in completion(CompletionContext(dict(operation="revise"), tuple(evidence), pending), True).reason
        )


def test_removed_scopes_and_obsolete_checks_cannot_return(tmp_path):
    import pytest
    from agents.group_design import STANDARDS, roles
    from agents.general import COMPLETION_STANDARDS
    from mediplan import ROLE_STEP_BUDGETS, TASKS, load_prompt
    from tools.group_brief import ALL
    from tools.group_design import tools

    assert set(ROLE_STEP_BUDGETS) == {a.name for a in roles()} == {"lead", "analyst", "topology", "layout"}
    assert set(ALL) == {
        "project",
        "design_brief",
        "ground_organization",
        "group_edit",
        "ground_study",
        "floor_layout",
    }
    registry = set(TASKS) | set(COMPLETION_STANDARDS) | set(STANDARDS)
    assert not registry & {"review", "area_review", "floor_review", "plan_delivery"}
    store = Store(tmp_path / "site.sqlite3")
    store.seed({"project": project(), "floor_review_report": {"obsolete": True}})
    graph = mediplan(None, store)
    assert {n for n in graph.get_graph().nodes if n.startswith("specialist_")} == {
        "specialist_analyst",
        "specialist_topology",
        "specialist_layout",
    }
    for agent in roles():
        assert "reviewer" not in load_prompt(agent.prompt).lower()
        assert not set(agent.read_keys) - set(ALL)
    assert {t.name for t in tools(store)} == {
        "program_ground_floor",
        "organize_ground_floor",
        "redesign_arrival",
        "study_ground_floor",
        "select_ground_floor",
    }
    for task, scope in [("floor_review", {"floor_revision": 1}), ("ground_delivery", {"review": False})]:
        with pytest.raises(ValueError):
            graph.invoke(dict(goal="obsolete", task_type=task, task_scope=scope), graph_config("stale"))
    assert store.read(["floor_layout"])["floor_layout"] == (0, None)


def test_site_obligations_without_archived_report():
    from tools.commission_input import complete
    from core.tools import ToolError
    import pytest

    p = project()
    complete(p, {})
    p["layout_site"]["entrance_anchors"][0]["point"] = [74, 90]
    with pytest.raises(ToolError, match="Offsite"):
        complete(p, {})
