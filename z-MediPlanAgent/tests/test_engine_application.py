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
            if fullname.startswith(("experiments.", "tools.reviewer", "agents.reviewer")) or re.search(
                r"(^|\.)layout(?:0[1-9]|1[0-8])", fullname, re.I
            ):
                raise AssertionError(fullname)

    sys.meta_path.insert(0, DenyLegacy())
    from mediplan import mediplan
    from core.store import Store
    from tempfile import TemporaryDirectory
    from test_four_roles import test_design_and_explicit_edit
    from ground_fixture import project, sample

    test_design_and_explicit_edit()
    with TemporaryDirectory() as folder:
        # The old generator must remain unreachable even for a project without any room schedule.
        from tools.commission_input import complete
        from core.tools import ToolError
        from mediplan import group_project

        request = project()
        schedule = {k: request.pop(k) for k in ("rooms", "trips")}
        fresh = Store(Path(folder) / "fresh.sqlite3")
        fresh.seed({"project": request})
        assert group_project(fresh)
        mediplan(None, fresh)
        try:
            complete(request, {})
        except ToolError as err:
            assert "room" in str(err)
        else:
            raise AssertionError("must not generate from missing obligations")
        complete(request, schedule)
        from layout_engine.study import study

        broken = sample() | dict(secondary=[], direct=[["R002", "R029"]])
        assert "same hub" in study(request, broken, [dict(order=[], breadth=43, link=2.8)])[0]["errors"][0]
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
