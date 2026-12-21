"""Exercise the public graph in a process where historical layout modules cannot load."""

from pathlib import Path
import subprocess
import sys
import unittest


def run():
    from importlib.abc import MetaPathFinder
    import re

    class DenyLegacy(MetaPathFinder):
        def find_spec(self, fullname, path, target=None):
            if re.search(r"(^|\.)layout(?:0[1-9]|1[0-8])", fullname, re.I):
                raise AssertionError(fullname)

    sys.meta_path.insert(0, DenyLegacy())
    from mediplan import graph_config, mediplan
    from core.store import Store
    from core.model import encode
    from test_design_study import project, sample
    from tempfile import TemporaryDirectory
    from langgraph.checkpoint.memory import InMemorySaver
    from tools.group_design import handoff

    def tool(name, **args):
        return (name, args)

    def job(agent, **scope):
        return tool("delegate", agent=agent, task_scope=scope, assignment="test")

    finish = tool("finish", status="completed", message="verified")
    publish = dict(expected_revision=0, decision="test")

    def choose(revision):
        return [
            job("layout", operation="compose", organization_revision=1),
            tool(
                "study_ground_floor",
                expected_revision=revision - 1,
                decision="test",
                organization_revision=1,
                edit_revision=revision - 1,
                controls=[dict(street=4.5, depth=4.8, pitch=7.8, weight=1)],
            ),
            tool("inspect_ground_study", study_revision=revision),
            tool(
                "select_ground_floor",
                expected_revision=revision - 1,
                decision="test",
                study_revision=revision,
                candidate=1,
            ),
            tool("measure_floor_layout", revision=revision),
            finish,
            tool("measure_floor_layout", revision=revision),
            job("reviewer", floor_revision=revision),
            tool("measure_floor_layout", revision=revision),
            tool(
                "review_floor_layout",
                expected_revision=revision - 1,
                decision="audited",
                floor_revision=revision,
                feedback="service connection",
                owner="topology",
            ),
            finish,
            finish,
        ]

    seq = [
        job("analyst", operation="program"),
        tool(
            "program_ground_floor",
            project_revision=1,
            areas={},
            waiting={"全科": 18, "儿科": 16},
            sharing="shared",
            predict=False,
            **publish,
        ),
        finish,
        job("topology", operation="organize", brief_revision=1),
        tool("organize_ground_floor", intent=sample(), brief_revision=1, **publish),
        finish,
        *choose(1),
        job("topology", operation="edit", floor_revision=1),
        tool(
            "redesign_arrival",
            replacement=sample()["groups"][0],
            direct=[["R029", "H049"]],
            floor_revision=1,
            report_revision=1,
            **publish,
        ),
        finish,
        *choose(2),
    ]

    class Script:
        def complete(self, messages, tools, publish):
            name, args = seq.pop(0)
            assert name in [t["function"]["name"] for t in tools], name
            return dict(
                role="assistant",
                content="",
                tool_calls=[
                    dict(
                        id="call" + str(len(seq)),
                        type="function",
                        function=dict(name=name, arguments=encode(args)),
                    )
                ],
            )

    with TemporaryDirectory() as folder:
        db = Store(Path(folder) / "app.sqlite3")
        db.seed({"project": project()})
        graph = mediplan(Script(), db, checkpointer=InMemorySaver())
        for version, op in enumerate(("design", "revise"), 1):
            out = graph.invoke(
                dict(goal="test", task_type="ground_delivery", task_scope=dict(operation=op, review=True)),
                graph_config("test" + op),
            )
            assert out["status"] == "completed", out["result"]
            scene = handoff(db)
            assert out["handoff_details"]["plan_id"] == scene["review"]["check"]["plan_id"]
            assert out["handoff_details"]["unverified_comment"] == "verified"
            assert scene["floor_revision"] == version and len(scene["review"]["check"]["routes"]) == 69
            assert not scene["review"]["check"]["errors"]
        assert scene["floor"]["change"]["base"] == 1
        assert db.read_revision("floor_review_report", 1)[1] is True
        assert not seq
        # An unselected proposal must not inherit a previously completed Lead acceptance.
        from core.completion import CompletionContext
        from agents.group_design import completion

        def pending(keys):
            records = db.read(keys)
            if "group_edit" in keys:
                records["group_edit"] = (2, dict(base=2))
            return records

        evidence = out["evidence"] + [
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
                CompletionContext(dict(operation="revise", review=True), tuple(evidence), pending), True
            ).reason
        )
        # The old generator must remain unreachable even for a project without any room schedule.
        from tools.commission_input import complete
        from core.tools import ToolError
        from mediplan import group_project

        request = project()
        schedule = {k: request.pop(k) for k in ("rooms", "trips")}
        fresh = Store(Path(folder) / "fresh.sqlite3")
        fresh.seed({"project": request})
        assert group_project(fresh)
        mediplan(Script(), fresh, checkpointer=InMemorySaver())
        try:
            complete(request, {})
        except ToolError as err:
            assert "room" in str(err)
        else:
            raise AssertionError("must not generate from missing obligations")
        complete(request, schedule)
        from layout_engine.study import study

        broken = sample() | dict(direct=[["R002", "R029"]])
        assert "same hub" in study(request, broken, [{}])[0]["errors"][0]
        assert not any(re.search(r"(^|\.)layout(?:0[1-9]|1[0-8])", k, re.I) for k in sys.modules)


class IndependentGraph(unittest.TestCase):
    def test_geometry_package_has_no_access_to_old_repository_tools(self):
        import ast

        root = Path(__file__).resolve().parents[1] / "layout_engine"
        allowed = set(sys.stdlib_module_names) | {"layout_engine", "networkx", "shapely", "ortools"}
        for file in root.rglob("*.py"):
            for node in ast.walk(ast.parse(file.read_text("utf8"))):
                if isinstance(node, ast.Import):
                    modules = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        self.assertEqual(node.level, 1, file)
                        continue
                    modules = [node.module]
                else:
                    continue
                self.assertFalse({k.split(".")[0] for k in modules} - allowed, file)

    def test_blocked_import_graph(self):
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-c",
                "import sys;sys.path.insert(0,'tests');from test_engine_application import run;run()",
            ],
            capture_output=True,
            text=True,
            encoding="utf8",
            cwd=Path(__file__).resolve().parents[1],
            timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1700:])
