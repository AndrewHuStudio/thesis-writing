"""Keep product layers independently editable, including imports made inside functions."""
import ast
from graphlib import TopologicalSorter
from pathlib import Path
import unittest


BACKEND = Path(__file__).resolve().parents[1]
ALLOWED = {
    "orchestration": {"orchestration", "agents", "tools", "integrations", "domain"},
    "agents": {"agents", "tools", "integrations", "domain"},
    "tools": {"tools", "integrations", "domain"},
    "integrations": {"integrations", "domain"},
    "domain": {"domain"},
}


class DependencyTests(unittest.TestCase):
    def test_dependency_direction_and_cycles(self):
        graph = TopologicalSorter()
        for layer, allowed in ALLOWED.items():
            for file in (BACKEND / layer).rglob("*.py"):
                module = ".".join(file.relative_to(BACKEND).with_suffix("").parts)
                package = module.split(".")[:-1]
                for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.Import):
                        targets = [name.name for name in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        prefix = package[:len(package) - node.level + 1] if node.level else []
                        if node.module:
                            prefix += node.module.split(".")
                        base = ".".join(prefix)
                        targets = []
                        for name in node.names:
                            submodule = BACKEND.joinpath(*prefix, name.name).with_suffix(".py")
                            targets.append(".".join([*prefix, name.name]) if submodule.is_file() else base)
                    else:
                        continue
                    for dependency in targets:
                        target_layer = dependency.split(".")[0]
                        self.assertNotIn(target_layer, {"run", "tests"}, f"{module} imports {dependency}")
                        if target_layer not in ALLOWED:
                            continue
                        self.assertIn(target_layer, allowed, f"{module} imports {dependency}")
                        if layer == target_layer == "agents":
                            self.assertEqual(module.split(".")[1], dependency.split(".")[1],
                                             f"Workflow must coordinate {module} and {dependency}")
                        graph.add(module, dependency)
        tuple(graph.static_order())
