"""Use the real entry without configuring an issuer, credentials or state."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from app.launch import launch
from core.data import Denied
from core.host import MANIFEST

ROOT = Path(__file__).resolve().parents[1]


class OfflineHost(unittest.TestCase):
    def setUp(self):
        self.payload = json.loads((ROOT / "examples/commission.json").read_bytes())

    def test_original_sample_is_not_the_seven_point_task(self):
        report = launch("check", self.payload)
        self.assertEqual(report["attempts"], 0)
        self.assertEqual(report["host"], "untrusted_host")
        self.assertEqual(report["deployment"], {"manifest_present": MANIFEST.is_file(), "digest_pinned": False})
        self.assertEqual(report["outbound"], {"reason": "seven_points_required"})
        self.assertFalse(report["authorized"])

    def test_formal_preflight_cannot_take_trust_from_task(self):
        for action in ("preflight", "run", "resume"):
            with self.assertRaisesRegex(Denied, "authorization_required"):
                launch(action, deepcopy(self.payload))
            with self.assertRaisesRegex(Denied, "untrusted_host"):
                launch(action, self.payload | {"authorization": {"scope": {"subject": "self"}},
                                              "host": {"state_root": "."}})
        with self.assertRaisesRegex(Denied, "expected_project"):
            launch("check", self.payload | {"host": {}})

    def test_receipt_does_not_accept_state_overrides(self):
        from app.results import read_selection
        with self.assertRaisesRegex(Denied, "invalid_identifier"):
            launch("receipt", {"job_id": "unit", "path": "arbitrary"})
        with self.assertRaisesRegex(Denied, "untrusted_host"):
            launch("receipt", {"job_id": "unit"})
        with self.assertRaisesRegex(Denied, "untrusted_host"):
            read_selection("0" * 64)

    def test_service_is_exact_and_path_must_come_from_host(self):
        from core.host import service, MODEL
        self.assertEqual(MODEL, "deepseek-v4.1-flash-1214/bd3")
        service("https://tokease.cn/test-only", MODEL)
        for endpoint in ("http://tokease.cn/a", "https://tokease.cn", "https://tokease.cn.example/a",
                         "https://tokease.cn@other.cn/a", "https://tokease.cn:8443/a",
                         "https://tokease.cn/a?trace=true", "https://tokease.cn/a#fragment",
                         "https://tokease.cn//a", "https://tokease.cn/../a", "https://tokease.cn/a\n"):
            with self.assertRaisesRegex(Denied, "wrong_service", msg=endpoint):
                service(endpoint, MODEL)
        with self.assertRaisesRegex(Denied, "wrong_service"):
            service("https://tokease.cn/test-only", MODEL + "x")

    def test_state_is_absolute_preexisting_and_not_a_file(self):
        from core.host import state_root
        self.assertEqual(state_root(str(ROOT / "tests")), ROOT / "tests")
        for path in (".", str(ROOT / "tests" / "missing-state"), str(ROOT / "__main__.py"),
                     str(ROOT / "core" / ".." / "tests")):
            with self.assertRaisesRegex(Denied, "wrong_state_root"):
                state_root(path)
