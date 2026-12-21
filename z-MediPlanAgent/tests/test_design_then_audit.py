"""A real graph with scripted, cost-free tools, independent of the live experiment."""

from pathlib import Path
from tempfile import TemporaryDirectory
from core.model import encode
from core.store import Store
from mediplan import mediplan, graph_config
from tools.group_design import handoff
from test_design_study import sample, project


def test_design_and_audit_are_separate():
    done = ("finish", dict(status="completed", message="test"))

    def job(agent, **scope):
        return ("delegate", dict(agent=agent, task_scope=scope, assignment="test"))

    fields = dict(expected_revision=0, decision="test")
    measure = ("measure_floor_layout", dict(revision=1))
    org = sample() | dict(entries={}, secondary=[])
    plan = [
        job("analyst", operation="program"),
        (
            "program_ground_floor",
            dict(
                **fields,
                project_revision=1,
                waiting={"全科": 16, "儿科": 14},
                areas={},
                predict=False,
                sharing="test",
            ),
        ),
        done,
        job("topology", operation="organize", brief_revision=1),
        ("organize_ground_floor", dict(**fields, brief_revision=1, intent=org)),
        done,
        job("layout", operation="compose", organization_revision=1),
        (
            "study_ground_floor",
            dict(
                **fields,
                organization_revision=1,
                edit_revision=0,
                controls=[
                    dict(
                        order=["0", "1", "4", "2", "3", "5"],
                        breadth=43,
                        link=2.8,
                        depth=4.8,
                        pitch=7.5,
                        weight=2,
                    )
                ],
            ),
        ),
        ("inspect_ground_study", dict(study_revision=1)),
        ("select_ground_floor", dict(**fields, study_revision=1, candidate=1)),
        measure,
        done,
        measure,
        done,
    ]
    audit = [
        measure,
        ("review_floor_layout", dict(**fields, floor_revision=1, feedback="unverified", owner="layout")),
        done,
    ]

    class Script:
        def __init__(self, actions):
            self.actions = actions

        def complete(self, messages, tools, publish):
            name, args = self.actions.pop(0)
            available = {x["function"]["name"]: x["function"] for x in tools}
            if "delegate" in available:
                assert "reviewer" not in available["delegate"]["parameters"]["properties"]["agent"]["enum"]
            assert name in available
            if self.actions is audit:
                assert not set(available) & {
                    "delegate",
                    "study_ground_floor",
                    "select_ground_floor",
                    "organize_ground_floor",
                }
            return dict(
                role="assistant",
                content="",
                tool_calls=[
                    dict(
                        id="c" + str(len(self.actions)),
                        type="function",
                        function=dict(name=name, arguments=encode(args)),
                    )
                ],
            )

    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "project.sqlite3")
        store.seed({"project": project()})
        design = mediplan(Script(plan), store).invoke(
            dict(goal="test", task_type="ground_delivery"), graph_config("design")
        )
        assert design["status"] == "completed" and not plan
        assert not any(e["agent"] == "reviewer" for e in design["evidence"])
        first = handoff(store)
        assert first["review"] is None and first["floor_revision"] == 1
        review = mediplan(Script(audit), store, entry="reviewer").invoke(
            dict(goal="test", task_type="floor_review", task_scope=dict(floor_revision=1)),
            graph_config("audit"),
        )
        assert review["status"] == "completed" and not audit
        report = handoff(store)
        assert report["floor"] == first["floor"] and report["review"]["check"] == first["check"]
        edit = [
            job("topology", operation="edit", floor_revision=1),
            (
                "redesign_arrival",
                dict(
                    **fields,
                    floor_revision=1,
                    report_revision=1,
                    replacement=org["groups"][0],
                    direct=[["R029", "H049"]],
                ),
            ),
            done,
            job("layout", operation="compose", organization_revision=1),
            (
                "study_ground_floor",
                dict(
                    decision="edit",
                    expected_revision=1,
                    organization_revision=1,
                    edit_revision=1,
                    controls=[
                        dict(
                            order=["0", "1", "4", "2", "3", "5"],
                            breadth=43,
                            link=2.8,
                            depth=4.8,
                            pitch=7.5,
                            weight=2,
                        )
                    ],
                ),
            ),
            ("inspect_ground_study", dict(study_revision=2)),
            (
                "select_ground_floor",
                dict(decision="change", expected_revision=1, study_revision=2, candidate=1),
            ),
            ("measure_floor_layout", dict(revision=2)),
            done,
            ("measure_floor_layout", dict(revision=2)),
            done,
        ]
        revised = mediplan(Script(edit), store).invoke(
            dict(goal="edit", task_type="ground_delivery", task_scope={"operation": "revise"}),
            graph_config("edit"),
        )
        assert revised["status"] == "completed" and not edit
        second = handoff(store)
        assert second["floor_revision"] == 2 and second["review"] is None
        assert second["floor"]["change"]["base"] == 1
        import pytest
        from core.tools import ToolError

        with pytest.raises(ToolError):
            handoff(store, 1)
