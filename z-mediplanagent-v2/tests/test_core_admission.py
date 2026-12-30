"""Only local transactions and outbox validation. No test issuer or model."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core.data import Denied, fingerprint
from core.contracts import ROLES
from core.provider import body
from core.store import Journal


class Boundary(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.db = Journal(Path(tmp.name) / "boundary.sqlite")
        self.initial = {"project": {"commission": "门诊"}}

    def begin(self, job="project", decision="first", initial=None):
        return self.db.begin(job, decision, "run", 0, initial or self.initial, 32)

    def test_active_excludes_another_job(self):
        self.begin()
        with self.assertRaisesRegex(Denied, "another_active_job"):
            self.begin("another", "other", {"project": {"commission": "二层门诊"}})

    def test_authorized_budget_values_are_positive_sqlite_integers(self):
        from core.budget import validate_limits
        for value in (0, -1, False, 2.5, 2**63):
            for limits in ((value,), (50, value), (50, 120, value), (None, None, value)):
                with self.subTest(limits=limits), self.assertRaisesRegex(Denied, "invalid_limit"):
                    validate_limits(*limits)
        with self.assertRaisesRegex(Denied, "invalid_limit"):
            validate_limits(None)

    def test_token_only_resume_never_extends_a_signed_task_budget(self):
        first = self.db.begin("job", "first", "run", 0, self.initial, 1, task_limit=2)
        first.reserve("Lead", "a", "first")
        first.close()
        with self.assertRaisesRegex(Denied, "task_limit_changed"):
            self.db.begin("job", "increase", "resume", 1, self.initial, None, token_pause=3000, task_limit=4)
        second = self.db.begin("job", "second", "resume", 1, self.initial, None, token_pause=3000)
        self.addCleanup(second.close)
        second.reserve("Lead", "b", "second")
        with self.assertRaisesRegex(Denied, "limit_reached"):
            second.reserve("Lead", "c", "third")
        self.assertEqual(self.db.usage("job")["attempts"], 2)

    def test_distinct_concurrent_jobs_cannot_both_enter(self):
        def claim(n):
            try:
                return self.begin(f"job-{n}", f"decision-{n}", {"project": {"test": n}})
            except Denied as error:
                self.assertEqual(str(error), "another_active_job")
        with ThreadPoolExecutor(4) as workers:
            winner, = filter(None, workers.map(claim, range(8)))
        winner.close()

    def test_last_debit_is_shared_with_correction_and_retry(self):
        session = self.db.begin("project", "first", "run", 0, self.initial, 32, task_limit=32)
        for i in range(30):
            session.reserve(ROLES[i % 4], str(i), fingerprint(i))
        self.assertEqual(session.reserve("Analyst", "correction", fingerprint(30)), 31)
        def retry(n):
            try:
                return session.reserve(ROLES[n % 4], f"retry-{n}", fingerprint(31))
            except Denied as error:
                self.assertEqual(str(error), "limit_reached")
        with ThreadPoolExecutor(4) as workers:
            self.assertEqual(list(filter(None, workers.map(retry, range(8)))), [32])
        from app.launch import assemble
        from core.authority import Permissions
        from core.runtime import collaborate
        roles, names, prompts = assemble()
        collaborate(roles, prompts, "门诊", session, Permissions(names, True), None, None)
        self.assertEqual(self.db.read_terminal(session.job)["terminal"], "limit_reached")
        session.close()
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.db.begin("project", "next", "resume", 1, self.initial, 32)

    def test_concurrent_terminals_have_one_immutable_winner(self):
        session = self.begin()
        prior = session.snapshot(("project",), ("selection",))
        def finish(status):
            try:
                session.publish(prior, {"selection": {"status": status, "completed": False}},
                                terminal=status)
                return status
            except Denied as error:
                self.assertEqual(str(error), "task_finished")
        with ThreadPoolExecutor(2) as workers:
            winner, = filter(None, workers.map(finish, ("blocked", "returned")))
        self.assertEqual(self.db.read_terminal(session.job)["terminal"], winner)
        self.assertEqual(session.status()["attempts"], 0)
        with self.assertRaisesRegex(Denied, "task_finished"):
            session.snapshot(("selection",), ())
        with self.assertRaisesRegex(Denied, "task_finished"):
            session.reserve("Layout", "sibling", fingerprint(1))

    def test_failure_in_a_shared_turn_prevents_sibling_debit(self):
        from app.launch import assemble
        from core.authority import Permissions
        from core.runtime import collaborate
        roles, names, prompts = assemble()
        session = self.begin()
        def stopped():
            raise Denied("stopped")
        with self.assertRaisesRegex(Denied, "stopped"):
            collaborate(roles, prompts, "门诊", session, Permissions(names, True), stopped, None)
        self.assertEqual(session.status()["attempts"], 0)
        with self.assertRaisesRegex(Denied, "task_finished"):
            session.reserve("Lead", "late", fingerprint(1))
        self.assertEqual(self.db.read_terminal("project")["terminal"], "blocked")

    def test_changed_job_does_not_reset_budget(self):
        first = self.begin()
        first.reserve("Analyst", "debit", fingerprint(1))
        first.close()
        with self.assertRaisesRegex(Denied, "project_already_started"):
            self.begin("renamed", "other")

    def test_unreviewed_context_cannot_be_encoded(self):
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            body("deepseek-v4.1-flash-1214/bd3", [{"role": "user", "content": "原始地址"}], [])

    def test_raw_tool_output_cannot_be_encoded(self):
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            body("deepseek-v4.1-flash-1214/bd3",
                 [{"role": "tool", "content": '{"geometry":{"bounds":[1,2,3,4]}}'}], [])

    def test_terminal_persists_across_connections(self):
        session = self.begin()
        snap = session.snapshot(("project",), ("selection",))
        session.publish(snap, {"selection": {"status": "returned", "completed": False}}, terminal="returned")
        self.assertEqual(session.status()["terminal"], "returned")
        with self.assertRaisesRegex(Denied, "task_finished"):
            session.reserve("Lead", "late", fingerprint(1))
        with self.assertRaisesRegex(Denied, "task_finished"):
            session.publish(snap, {})
        session.close()
        before = self.db.path.read_bytes()
        receipt = self.db.read_terminal("project")
        self.assertEqual(receipt["terminal"], "returned")
        self.assertEqual(receipt["attempts"], 0)
        self.assertIsNone(receipt["slot"])
        with self.assertRaisesRegex(Denied, "not_selected"):
            self.db.read_selection(receipt["receipt_id"], None)
        self.assertEqual(before, self.db.path.read_bytes())
        with self.assertRaisesRegex(Denied, "task_finished"):
            Journal(self.db.path).begin("project", "next", "resume", 2, self.initial, 32)

    def test_failed_publication_does_not_seal_the_job(self):
        session = self.begin()
        snap = session.snapshot(("project",), ("selection",))
        session.publish(snap, {"selection": {"status": "withdrawn"}})
        with self.assertRaisesRegex(Denied, "stale_input"):
            session.publish(snap, {"selection": {"status": "blocked"}}, terminal="blocked")
        self.assertNotIn("terminal", session.status())
        self.assertEqual(session.reserve("Layout", "next", fingerprint(2)), 1)

    def test_no_unbound_return_and_no_success_by_terminal_string(self):
        session = self.begin()
        snapshot = session.snapshot(("project",), ("selection",))
        for state, change in (("returned", {}), ("selected", {}),
                              ("returned", {"selection": {"status": "returned", "completed": True}})):
            with self.subTest(state=state), self.assertRaisesRegex(Denied, "invalid_terminal"):
                session.publish(snapshot, change, terminal=state)
        self.assertEqual(session.status(), {"attempts": 0, "revision": 1, "versions": {"project": 1}})
