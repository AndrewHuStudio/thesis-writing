"""Prove the public capabilities work with no role registry, solver or app entry."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SharedBoundaries(unittest.TestCase):
    def test_importing_reusable_capabilities_does_not_load_the_application(self):
        code = """
import sys
sys.path.insert(0, sys.argv[1])
from shared import geometry, knowledge, medigraph, requirements
from shared.spatial.precheck import check_area, organization_conflict
from shared.spatial.site import check_boundaries
from shared.spatial.verification import verify
from shared.drawing.sheet import render
assert medigraph.taxonomy()
assert requirements.bind({"commission": "全科门诊。"}, 1)["hard"]
assert not {"agents", "app", "layout_engine", "core.runtime", "core.engine"} & sys.modules.keys()
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code, str(ROOT)],
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_drawing_command_remains_available(self):
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", ".", "draw", "--help"],
                                cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"RECEIPT_ID", result.stdout)

    def test_role_policy_cannot_add_ungranted_tools_or_widen_enums(self):
        from dataclasses import replace
        from app.launch import assemble
        from core.authority import Permissions
        from core.data import Denied
        from core.engine import turn_tools
        roles, _, _ = assemble()
        permissions = Permissions({"Topology": ("predict_access",)}, False, stop_after="topology")
        for rule in (lambda state: {"publish_topology": {}},
                     lambda state: {"predict_access": {("properties", "method"): ["unknown"]}}):
            role = replace(roles["Topology"], stage_rules={"topology": rule})
            with self.assertRaisesRegex(Denied, "invalid_tool_policy"):
                turn_tools(role, permissions)
