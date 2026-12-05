"""Exercise the same process entry point as the runtime without starting Rhino."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


ENTRY = Path(__file__).resolve().parents[1] / "backend" / "api.py"


class BackendProtocolTests(unittest.TestCase):
    def call_backend(self, request):
        with TemporaryDirectory() as workdir:
            return subprocess.run(
                [sys.executable, "-I", "-B", str(ENTRY)],
                input=json.dumps(request).encode("utf-8"),
                capture_output=True,
                cwd=workdir,
                timeout=5,
            )

    def test_health_from_outside_project(self):
        result = self.call_backend({"protocol": 1, "operation": "health"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"protocol": 1, "status": "ready"})

    def test_unknown_operation_fails_without_a_success_response(self):
        result = self.call_backend({"protocol": 1, "operation": "unknown"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), b"")

    def test_unsupported_protocol_fails_without_a_success_response(self):
        result = self.call_backend({"protocol": 2, "operation": "health"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), b"")
