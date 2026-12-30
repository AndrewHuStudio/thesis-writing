"""Local transactional invariants. These tests never construct a provider or issue grants."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core.contracts import ROLES
from core.data import Denied, fingerprint
from core.store import Journal


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "unit.sqlite"
        self.journal = Journal(self.path)
        self.origin = {"input": {"v": 1}}

    def begin(self, decision="d", action="run", revision=0, limit=32):
        return self.journal.begin("r", decision, action, revision, self.origin, limit)

    def test_claim_survives_new_connection_and_replay(self):
        def take(_):
            try:
                return Journal(self.path).begin("r", "d", "run", 0, self.origin, 32)
            except Denied:
                return None
        with ThreadPoolExecutor(6) as pool:
            session, = filter(None, pool.map(take, range(16)))
        session.close()
        with self.assertRaises(Denied):
            self.begin("d", "resume", 1)
        with self.assertRaises(Denied):
            self.begin("e", "resume", 2)
        with self.assertRaises(Denied):
            self.journal.begin("r", "e", "resume", 1, self.origin, 32, build="changed")
        self.begin("e", "resume", 1).close()

    def test_one_limit_and_no_refund(self):
        session = self.journal.begin("r", "d", "run", 0, self.origin, 32, task_limit=32)
        def debit(i):
            try:
                return session.reserve(ROLES[i % 4], str(i), fingerprint(i))
            except Denied:
                return None
        self.assertEqual([debit(i) for i in range(4)], [1, 2, 3, 4])
        self.assertIsNone(debit(1))
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sorted(filter(None, pool.map(debit, range(4, 43)))), list(range(5, 33)))
        session.close()
        with self.assertRaises(Denied):
            self.begin("next", "resume", 1)

    def test_explicit_allowance_can_cross_the_old_fixed_cap(self):
        session = self.begin(limit=40)
        for i in range(40):
            self.assertEqual(session.reserve("Lead", str(i), "offline"), i + 1)
        with self.assertRaisesRegex(Denied, "limit_reached"):
            session.reserve("Lead", "overflow", "offline")
        session.close()
        resumed = self.begin("next", "resume", 1, limit=1)
        self.assertEqual(resumed.reserve("Analyst", "new", "offline"), 41)
        resumed.close()

    def test_new_admission_cannot_expand_the_signed_task_budget(self):
        first = self.journal.begin("r", "d", "run", 0, self.origin, 2, task_limit=3)
        first.reserve("Lead", "first", "offline")
        first.close()
        with self.assertRaisesRegex(Denied, "task_limit_changed"):
            self.journal.begin("r", "next", "resume", 1, self.origin, 5, task_limit=6)
        second = self.begin("next", "resume", 1, limit=5)
        self.assertEqual(second.reserve("Lead", "second", "offline"), 2)
        self.assertEqual(second.reserve("Lead", "third", "offline"), 3)
        with self.assertRaisesRegex(Denied, "limit_reached"):
            second.reserve("Lead", "fourth", "offline")
        second.close()
        self.assertEqual(self.journal.usage("r")["task_limit"], 3)

    def test_conflict_is_atomic_and_stale_outputs_are_hidden(self):
        session = self.begin()
        first = session.snapshot(("input",), ("a", "b"))
        session.publish(first, {"a": 1})
        with self.assertRaises(Denied):
            session.publish(first, {"a": 2, "b": 2})
        self.assertNotIn("b", session.snapshot(("b",), ()).data)
        session.publish(session.snapshot(("a",), ("b",)), {"b": 7})
        with self.assertRaisesRegex(Denied, "cyclic_dependency"):
            session.publish(session.snapshot(("b",), ("a",)), {"a": 3})
        session.publish(session.snapshot(("input",), ("a",)), {"a": 3})
        view = session.snapshot(("a", "b"), ())
        self.assertEqual(view.data, {"a": 3})
        self.assertEqual(view.versions, {"a": 2, "b": 1})
        with self.assertRaises(Denied):
            session.publish(view, {"a": 4})
        with self.assertRaises(Denied):
            session.publish(session.snapshot((), ("input",)), {"input": 2})

    def test_resume_closes_old_permissions_and_honors_new_limit(self):
        old = self.begin(limit=1)
        view = old.snapshot(("input",), ("x",))
        self.assertEqual(old.reserve("Lead", "i", fingerprint(1)), 1)
        with self.assertRaises(Denied):
            self.begin("e", "resume", 1)
        old.close()
        new = self.begin("e", "resume", 1, limit=1)
        with self.assertRaises(Denied):
            new.publish(view, {"x": 3})
        with self.assertRaises(Denied):
            old.reserve("Lead", "j", fingerprint(1))
        self.assertEqual(new.reserve("Lead", "k", fingerprint(2)), 2)
        with self.assertRaises(Denied):
            new.reserve("Lead", "l", fingerprint(3))

    def test_same_key_and_revision_history_after_reopen(self):
        session = self.begin()
        def save(key, inputs):
            snapshot = session.snapshot(inputs, (key,))
            session.publish(snapshot, {key: 1})
            self.assertIn(key, session.snapshot((key,), ()).data)
        save("draft", ("input", "draft"))
        previous = session.snapshot(("input", "draft"), ("draft",))
        save("draft", ("input", "draft"))
        with self.assertRaises(Denied):
            session.publish(previous, {"draft": 1})
        save("brief", ("draft",))
        save("predictions", ("brief",))
        save("topology", ("brief", "predictions"))
        save("revision", ("topology",))
        change = session.snapshot(("input", "draft"), ("draft",), history=("revision",))
        save("revision", ("topology",))
        with self.assertRaises(Denied):
            session.publish(change, {"draft": 2})
        change = session.snapshot(("input", "draft"), ("draft",), history=("revision",))
        session.publish(change, {"draft": 2})
        version = session.status()["revision"]
        session.close()
        reopened = Journal(self.path).begin("r", "new", "resume", version, self.origin, 2)
        keys = ("draft", "brief", "predictions", "topology", "revision")
        self.assertEqual(reopened.snapshot(keys, ()).data, {"draft": 2})
        self.assertEqual(reopened.provenance("draft")["history"]["revision"], 2)
        reopened.publish(reopened.snapshot(("draft",), ("brief",)), {"brief": 2})
        self.assertEqual(reopened.snapshot(keys, ()).data, {"draft": 2, "brief": 2})
