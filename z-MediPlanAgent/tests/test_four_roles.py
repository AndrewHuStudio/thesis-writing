"""A real graph with scripted, cost-free tools, independent of the live experiment."""

from pathlib import Path
from tempfile import TemporaryDirectory
from core.model import encode
from core.store import Store
from mediplan import mediplan, graph_config
from tools.group_design import handoff
from ground_fixture import sample, project


def test_design_and_explicit_edit():
    done = ("finish", dict(status="completed", message="test"))

    def job(agent, **scope):
        return ("delegate", dict(agent=agent, task_scope=scope, assignment="test"))

    fields = dict(expected_revision=0, decision="test")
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
        ("select_ground_floor", dict(**fields, study_revision=1, candidate=1)),
        done,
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
            if name in {"program_ground_floor", "select_ground_floor", "study_ground_floor", "organize_ground_floor"}:
                props = available[name]["parameters"]["properties"]
                assert props["expected_revision"]["const"] == args["expected_revision"]
            assert name in available
            assert "measure_floor_layout" not in available
            assert "floor_review_report" not in encode(messages)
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
        assert first["floor_revision"] == 1 and "review" not in first
        assert first["check"]["reachable"] == 69
        edit = [
            job("topology", operation="edit", floor_revision=1),
            (
                "redesign_arrival",
                dict(
                    **fields,
                    floor_revision=1,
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
            (
                "select_ground_floor",
                dict(decision="change", expected_revision=1, study_revision=2, candidate=1),
            ),
            done,
            done,
        ]
        revised = mediplan(Script(edit), store).invoke(
            dict(goal="edit", task_type="ground_delivery", task_scope={"operation": "revise"}),
            graph_config("edit"),
        )
        assert revised["status"] == "completed" and not edit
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

        evidence = revised["evidence"] + [
            dict(
                agent="topology",
                tool="redesign_arrival",
                receipt={"ok": True},
                artifact=dict(key="group_edit", revision=2),
            )
        ]
        assert (
            "Pending edit"
            in completion(
                CompletionContext(dict(operation="revise"), tuple(evidence), pending), True
            ).reason
        )
