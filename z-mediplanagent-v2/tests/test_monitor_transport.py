"""Exercise serial admission, actual HTTP framing and journaling against a disconnected stream."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import patch

from app.launch import assemble
from core import provider
from core.authority import design_review
from core.budget import PauseRequested
from core.data import Denied, fingerprint
from core.host import Host, MODEL, journal_path
from core.receipts import ReadOnlyJournal
from core.runtime import collaborate
from test_core_outbound import specimen
from test_core_transport import Offline


class MonitoredTransport(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "workspace")
        self.addCleanup(tmp.cleanup)
        self.host = Host(b"", "local", "https://offline.invalid/example", MODEL, Path(tmp.name))
        self.journal = ReadOnlyJournal(journal_path(self.host, "run"))
        self.roles, self.catalog, self.prompts = assemble()
        self.initial = {"project": specimen()}
        fields, _ = design_review(self.catalog)
        self.scope = fields | dict(project=fingerprint(self.initial), job="offline", subject="local", build="test",
                                   expires=int(time())+120, endpoint=self.host.endpoint, model=MODEL, limit=None,
                                   autonomous=True)

    def exercise(self, stream, *, resume=False, decision=None):
        action = "resume" if resume else "run"
        scope = self.scope | dict(action=action, decision=decision or action, revision=int(resume))
        with (patch.object(provider, "authenticate", return_value=(self.host, scope)),
              patch.object(provider, "trusted_host", return_value=self.host),
              patch.object(provider, "HTTPSConnection", side_effect=lambda host, timeout: stream.open(timeout)),
              patch.dict(os.environ, MEDIPLAN_V2_API_KEY="fixture"),
              provider.execution({}, action, self.initial, lambda: "test", "test",
                                 self.catalog, self.roles, self.prompts) as resources):
            collaborate(self.roles, self.prompts, self.initial["project"]["commission"], *resources)

    def test_connection_failure_keeps_checkpoint_and_only_fresh_grant_can_try_again(self):
        offline = Offline(connect=ConnectionRefusedError())
        with self.assertRaisesRegex(PauseRequested, "service_unavailable"):
            self.exercise(offline)
        self.assertEqual((offline.connections, offline.posts), (1, 0))
        status = self.journal.usage("offline")
        self.assertEqual((status["state"], status["attempts"]), ("paused", 1))
        self.assertEqual(status["monitor"]["trigger"]["signal"], "connection_refused")
        self.assertNotIn("fixture", str(status))
        again = Offline(connect=TimeoutError())
        with self.assertRaisesRegex(PauseRequested, "service_unavailable"):
            self.exercise(again, resume=True)
        self.assertEqual((again.connections, again.posts), (1, 0))
        self.assertEqual(self.journal.usage("offline")["attempts"], 2)
        with self.assertRaisesRegex(PauseRequested, "service_unavailable"):
            self.exercise(again, resume=True, decision="verified_offline")
        self.assertEqual((again.connections, again.posts), (2, 0))

    def test_uncertain_delivery_seals_and_cannot_be_retried(self):
        stream = Offline(wait=TimeoutError())
        with self.assertRaisesRegex(Denied, "timeout"):
            self.exercise(stream)
        status = self.journal.usage("offline")
        self.assertEqual((status["terminal"], status["attempts"]), ("blocked", 1))
        self.assertEqual(status["monitor"]["failure"], "delivery_unknown")
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.exercise(stream, resume=True)
        self.assertEqual(stream.posts, 1)

    def test_unsigned_mode_or_parallel_execution_cannot_open_a_connection(self):
        stream = Offline()
        for mode, parallel in ((False, False), (True, True), (1, False), ("yes", False)):
            self.scope.update(autonomous=mode, parallel=parallel)
            with self.subTest(mode=mode, parallel=parallel), self.assertRaises(Denied):
                self.exercise(stream)
        self.assertEqual(stream.opens, 0)
        self.assertFalse(self.journal.path.exists())
