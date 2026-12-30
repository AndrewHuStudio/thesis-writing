"""The public command distinguishes a sealed physical attempt from refusal at admission."""
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app import launch
from core import provider
from core.authority import Permissions
from core.data import Denied, decode, encode
from core.disclosure import policies
from core.host import MODEL
from core.store import Journal
from test_core_transport import Offline


class FailureStatus(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.payload = decode((root / "examples/commission_five_specialties.json").read_bytes())
        temp = TemporaryDirectory(dir=root / "tests")
        self.addCleanup(temp.cleanup)
        self.host = SimpleNamespace(root=Path(temp.name))
        self.journal = Journal(self.host.root / "local.sqlite")
        self.session = self.journal.begin("private-job", "local", "run", 0, self.payload, 12)
        self.addCleanup(self.session.close)
        roles, tools, prompts = launch.assemble()
        self.permissions = Permissions(tools, False)
        self.wires = policies(roles, prompts, self.permissions, self.payload["project"], reads=self.session.reads)

    def command(self, wire):
        def complete(role, attempt, messages, tools):
            raw = provider.body(MODEL, messages, tools, policy=self.wires[role])
            seq = provider.reserve_request(self.session, role, attempt, raw)
            return provider._exchange(self.session, seq, self.session.status, time() + 300, wire.open,
                                      lambda conn: conn.request("POST", "/", raw))

        resources = self.session, self.permissions, self.session.status, complete
        stdout, stderr = StringIO(), StringIO()
        with patch("app.launch.authenticate", return_value=(self.host, {})), \
                patch("core.provider.execution", return_value=nullcontext(resources)), \
                patch("sys.stdin", SimpleNamespace(buffer=BytesIO(encode(self.payload)))), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = launch.execute("run", True)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_timeout_after_write_reports_one_sealed_attempt_with_no_retry(self):
        wire = Offline((TimeoutError("private"),))
        code, output, error = self.command(wire)
        self.assertEqual((code, error, wire.posts), (0, "", 1))
        receipt = self.journal.read_terminal(self.session.job)
        self.assertEqual(decode(output), dict(
            status="blocked", terminal="blocked", state="sealed", receipt_id=receipt["receipt_id"],
            attempts=1, revision=receipt["revision"], role="Lead", sequence=1, reason="timeout",
            phase="wait_response", response_read="no_bytes", delivery="unknown", retryable=False,
            resumable=False))

    def test_stale_or_inconsistent_evidence_cannot_be_used_as_a_fresh_result(self):
        self.command(Offline((TimeoutError("private"),)))
        job = self.session.job
        usage = self.journal.usage(job)
        receipt = self.journal.read_terminal(job)
        step = usage["steps"][-1]
        for stale in (dict(admissions=[*usage["admissions"], {"reserved": 0}]),
                      dict(revision=usage["revision"] + 1), dict(attempts=2),
                      dict(steps=[step | {"role": "Analyst"}]), dict(steps=[step | {"sequence": 2}]),
                      dict(steps=[step | {"delivery": "responded"}]), dict(steps=[]),
                      dict(terminal="selected"), dict(state="paused")):
            with self.subTest(fields=list(stale)), patch.object(self.journal, "usage", return_value=usage | stale):
                self.assertIsNone(launch._sealed_transport_failure(self.journal, job, "timeout"))
        self.assertIsNone(launch._sealed_transport_failure(self.journal, job, "broken_pipe"))
        with patch.object(self.journal, "read_terminal", return_value=receipt | {"stop": {"reason": "no_progress"}}):
            self.assertIsNone(launch._sealed_transport_failure(self.journal, job, "timeout"))

    def test_unsealed_error_is_still_refused(self):
        with patch("core.runtime.collaborate", side_effect=Denied("timeout")):
            code, output, error = self.command(Offline())
        self.assertEqual((code, output, decode(error)), (2, "", dict(status="refused", reason="timeout")))
        self.assertEqual(self.journal.usage(self.session.job)["attempts"], 0)

    def test_unadmitted_request_has_no_receipt(self):
        stdout, stderr = StringIO(), StringIO()
        with patch("sys.stdin", SimpleNamespace(buffer=BytesIO(encode(self.payload)))), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = launch.execute("resume", True)
        self.assertEqual((code, stdout.getvalue(), decode(stderr.getvalue())),
                         (2, "", dict(status="refused", reason="authorization_required")))

    def test_connection_failure_is_distinct_from_unknown_delivery(self):
        wire = Offline(connect=ConnectionRefusedError("private"))
        code, output, error = self.command(wire)
        self.assertEqual((code, error, wire.posts), (0, "", 0))
        report = decode(output)
        self.assertEqual((report["reason"], report["phase"], report["delivery"], report["retryable"]),
                         ("connection_refused", "connect", "not_sent", False))
