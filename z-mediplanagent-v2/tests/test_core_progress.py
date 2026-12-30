"""Exercise the actual request boundary with native tools and an isolated journal only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.launch import assemble
from core import provider, runtime
from core.authority import Permissions
from core.data import Denied, decode, encode, fingerprint
from core.disclosure import policies
from core.engine import catalog, use_tool
from core.handoff import delegation_goals
from core.host import MODEL
from core.store import Journal
from test_agents_program import program


class Progress(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.project = decode((root / "examples/commission_five_specialties.json").read_bytes())["project"]
        self.roles, names, self.prompts = assemble()
        self.goals = delegation_goals(self.roles["Lead"], names)
        self.access = Permissions(names, False, "role_context_tools_same_role_validation")
        tmp = TemporaryDirectory(dir=root / "tests")
        self.addCleanup(tmp.cleanup)
        self.journal = Journal(Path(tmp.name) / "offline.sqlite")
        self.session = self.journal.begin("isolated", "unit", "run", 0, {"project": self.project}, 32)
        self.addCleanup(self.session.close)
        self.task = "1" * 32

    def call(self, name, tool, args=None, *, sequence=None):
        role = self.roles[name]
        turn = self.session.snapshot(role.reads, role.writes)
        kwargs = {} if sequence is None else {"sequence": sequence}
        result = use_tool(self.session, self.access, role, tool, args or {}, turn, self.task,
                          self.project["commission"], self.session.status, **kwargs)
        return {"name": tool, "result": result}

    def frame(self, role="Lead", records=(), task=None, feedback=None):
        objective = self.project["commission"] if role == "Lead" else self.goals[role][0]
        return runtime.prepare_turn(self.roles, self.prompts, self.session, self.access, role,
                                    objective, task or self.task, records, feedback)

    def child(self, parent, target="Analyst"):
        return runtime.delegate_frame(self.roles, self.prompts, self.session, self.access, parent,
                                      {"role": target, "goal": self.goals[target][0]})

    def raw(self, frame):
        wire = policies(self.roles, self.prompts, self.access, self.project,
                        reads=self.session.reads)[frame.role]
        return provider.body(MODEL, frame.messages, frame.definitions, policy=wire)

    def debit(self, frame, seq):
        return provider.reserve_request(self.session, frame.role, fingerprint(seq), self.raw(frame))

    def test_real_commission_success_is_visible(self):
        rec = self.call("Lead", "read_commission")
        wire = policies(self.roles, self.prompts, self.access, self.project)["Lead"]
        brief = wire.receipt(rec)
        self.assertEqual(brief["status"], "ok")
        self.assertEqual(brief["versions"], {"project": 1, "revision": 0})
        rec["result"]["output"]["versions"]["private"] = "unlisted"
        with self.assertRaises(Denied):
            wire.receipt(rec)

    def test_declaration_per_round_and_real_child_frame(self):
        initial = self.frame()
        self.raw(initial)
        rec = self.call("Lead", "read_commission")
        current = self.frame(records=[rec])
        names = lambda frame: [d["function"]["name"] for d in frame.definitions]
        self.assertEqual(names(current), [n for n in names(initial) if n != "read_commission"])
        self.assertIn("report_blocked", names(current))
        self.assertIn("delegate", names(current))
        self.assertIn("read_commission", names(self.frame(task="2" * 32)))
        self.assertNotIn("read_commission", names(self.frame()))
        for bad in (initial.definitions, current.definitions[1:], []):
            with self.assertRaises(Denied):
                self.raw(replace(current, definitions=bad))
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.call("Lead", "read_commission")
        with self.assertRaises(Denied):
            self.child(replace(current, definitions=current.definitions[1:]))
        child = self.child(current)
        self.assertEqual((child.role, child.parent_id), ("Analyst", current.task_id))
        self.assertNotEqual(child.task_id, self.task)
        self.assertIn("audit_program", names(child))
        self.assertNotIn("delegate", names(child))
        ctx = decode(decode(self.raw(child))["messages"][1]["content"])
        self.assertEqual((ctx["task"], ctx["goal"]), (child.task_id, self.goals["Analyst"][0]))
        self.assertEqual(ctx["data"]["project"], self.project)
        self.assertNotIn("parent_id", ctx)
        self.assertEqual(self.session.status()["attempts"], 0)
        self.call("Analyst", "audit_program", program() | {"project_version": 1})
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.child(current)
        self.assertNotIn("read_commission", names(self.frame()))
        self.call("Lead", "request_revision", dict(target="Analyst", source="draft",
                  source_version=1, reason="复核", affected=["诊室"]))
        self.assertIn("read_commission", names(self.frame()))
        self.raw(self.frame())

    def test_unauthorized_delegation(self):
        self.access = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program",)}, False)
        frame = self.frame()
        with self.assertRaisesRegex(Denied, "role_denied"):
            self.child(frame, "Layout")
        self.access = Permissions({"Lead": ("read_commission",), "Analyst": ("audit_program",)}, False)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.child(self.frame())
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_failed_publication_does_not_consume_one_time_read(self):
        self.debit(self.frame("Analyst"), 1)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.call("Lead", "read_commission", sequence=1)
        self.assertIn("read_commission", [t["function"]["name"] for t in self.frame().definitions])
        self.call("Lead", "read_commission")
        self.assertNotIn("read_commission", [t["function"]["name"] for t in self.frame().definitions])

    def test_bad_declarations(self):
        lead = self.roles["Lead"]
        commission, revision = lead.tools[:2]
        for tool in (replace(commission, once_per_version=("selection",)),
                     replace(commission, once_per_version=("project", "project")),
                     replace(revision, once_per_version=revision.inputs + revision.history)):
            with self.assertRaisesRegex(Denied, "invalid_once"):
                catalog(self.roles | {"Lead": replace(lead, tools=(tool,))})

    def test_lead_third_identical_effective_request_stops_before_debit(self):
        self.assertEqual(self.debit(self.frame(), 1), 1)
        rec = self.call("Lead", "read_commission", sequence=1)
        second = self.frame(records=[rec])
        self.assertEqual(self.debit(second, 2), 2)
        self.assertEqual(self.raw(second), self.raw(self.frame(records=[rec])))
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.debit(self.frame(records=[rec]), 3)
        report = self.journal.read_terminal("isolated")
        self.assertEqual((report["attempts"], report["terminal"]), (2, "blocked"))
        self.assertEqual(report["stop"], dict(reason="no_progress", role="Lead",
                                              same_as=2, refused_sequence=3))
        self.assertEqual(report["steps"][0]["tools"], ["read_commission"])
        self.assertEqual(report["steps"][0]["outcome"], "read_only")
        self.assertEqual(report["steps"][0]["versions"]["project"], 1)
        self.assertNotIn(self.project["commission"], encode(report).decode())
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.frame()

    def test_short_cycle_without_once_rule_and_new_anonymous_task(self):
        role = "Topology"
        # Both tasks read once so the repeatable dictionary sees the same tool set.
        self.call(role, "read_commission")
        a = self.call(role, "prediction_dictionary")
        first = self.frame(role, [a])
        self.assertEqual(self.debit(first, 1), 1)

        self.task = "3" * 32
        b = self.call(role, "read_commission")
        middle = self.frame(role, [b])
        self.assertEqual(first.definitions, middle.definitions)
        self.assertEqual(self.debit(middle, 2), 2)
        again = self.call(role, "prediction_dictionary", sequence=2)
        last = self.frame(role, [again])
        self.assertEqual(a, again)
        self.assertNotEqual(first.task_id, last.task_id)
        self.assertEqual(first.turn, last.turn)
        self.assertEqual(first.definitions, last.definitions)
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.debit(last, 3)
        report = self.journal.read_terminal("isolated")
        self.assertEqual((report["terminal"], report["attempts"]), ("blocked", 2))
        self.assertEqual(report["stop"], dict(reason="no_progress", role=role, same_as=1, refused_sequence=3))
        self.assertEqual([step["delivery"] for step in report["steps"]], ["not_sent", "not_sent"])

    def test_same_goal_child_cannot_reset_progress_by_replacing_task_id(self):
        parent = self.frame()
        one, two = self.child(parent), self.child(parent)
        self.assertNotEqual(self.raw(one), self.raw(two))
        self.debit(one, 1)
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.debit(two, 2)
        self.assertEqual(self.journal.read_terminal("isolated")["stop"]["role"], "Analyst")

    def test_different_permitted_objective_and_real_version_can_proceed(self):
        parent = self.frame()
        self.debit(self.child(parent), 1)
        args = {"role": "Analyst", "goal": self.goals["Analyst"][1]}
        other = runtime.delegate_frame(self.roles, self.prompts, self.session, self.access, parent, args)
        self.debit(other, 2)
        self.call("Analyst", "audit_program", program() | {"project_version": 1}, sequence=2)
        self.debit(self.child(self.frame()), 3)
        self.assertEqual(self.session.status()["attempts"], 3)
        self.assertEqual(self.session.status()["versions"]["draft"], 1)

    def test_unrelated_counter_or_duplicate_history_is_not_progress(self):
        role = "Topology"
        dictionary = self.call(role, "prediction_dictionary")
        before = self.call(role, "read_commission")
        first = self.frame(role, [dictionary, before])
        self.assertEqual(self.debit(first, 1), 1)
        audit = self.call("Analyst", "audit_program", program() | {"project_version": 1})
        self.assertEqual(audit["result"]["published"], {"draft": 1})

        self.task = "2" * 32
        after = self.call(role, "read_commission")
        lookup = self.call(role, "prediction_dictionary")
        repeated = self.call(role, "prediction_dictionary")
        self.assertEqual(lookup, repeated)
        self.assertNotEqual(before["result"]["revision"], after["result"]["revision"])
        last = self.frame(role, [after, lookup, repeated])
        self.assertEqual(first.turn, last.turn)
        self.assertEqual(first.definitions, last.definitions)
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.debit(last, 2)
        report = self.journal.read_terminal("isolated")
        self.assertEqual((report["terminal"], report["attempts"]), ("blocked", 1))
        self.assertEqual(report["stop"], dict(reason="no_progress", role=role, same_as=1, refused_sequence=2))
        self.assertEqual([step["delivery"] for step in report["steps"]], ["not_sent"])

    def test_no_counterfeit_scope_or_out_of_scope_tool_in_audit(self):
        frame = self.frame()
        self.debit(frame, 1)
        self.call("Lead", "read_commission", sequence=1)
        payload = decode(frame.messages[1]["content"])
        payload["versions"].pop("revision")
        changed = replace(frame, messages=runtime.first_messages(self.prompts["Lead"], payload))
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.raw(changed)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.session.record(1, names=["unregistered_private_value"])
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.call("Analyst", "audit_program", program() | {"project_version": 1}, sequence=1)
        self.assertEqual(self.session.status()["versions"], {"project": 1})

    def test_local_outcomes_and_usage_allowlist(self):
        from core.attempts import fixed_reason, usage_counts
        self.assertEqual(usage_counts(dict(prompt_tokens=0, completion_tokens=9, total_tokens=9,
                                           details="private")), {"prompt_tokens": 0,
                          "completion_tokens": 9, "total_tokens": 9})
        for unsafe in (None, "private", dict(total_tokens=True, completion_tokens=-1,
                                             prompt_tokens="secret"), {"total_tokens": 2**70}):
            self.assertIsNone(usage_counts(unsafe))
        self.assertEqual(fixed_reason(Denied("private failure"), "transport_error"), "transport_error")
        frame = self.frame()
        self.debit(frame, 1)
        self.call("Lead", "report_blocked", {"reason": "仅限本地的阻断详情"}, sequence=1)
        prior = self.journal.path.read_bytes()
        report = self.journal.read_terminal("isolated")
        self.assertEqual(prior, self.journal.path.read_bytes())
        self.assertEqual(report["terminal"], "blocked")
        self.assertNotIn("stop", report)
        self.assertNotIn("仅限本地", encode(report).decode())
        self.assertNotIn(self.project["commission"], encode(report).decode())
        self.assertEqual(report["steps"], [dict(sequence=1, role="Lead", versions=frame.turn.versions,
                         tools=["report_blocked"], outcome="blocked", reason="reported_blocked",
                         delivery="not_sent", usage=None)])
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.record(1, outcome="finished")
        with self.journal.transaction() as db:
            db.execute("UPDATE attempt_steps SET summary=?", (encode({}),))
        with self.assertRaisesRegex(Denied, "receipt_mismatch"):
            self.journal.read_terminal("isolated")

    def test_changes_of_role_relevant_state_or_validation_are_progress(self):
        lead = self.frame()
        self.debit(lead, 1)
        child = self.child(lead)
        self.debit(child, 2)
        schemas = {row["function"]["name"]: row["function"]["parameters"] for row in child.definitions}
        feedback = runtime.validate_action("audit_program", {}, schemas, self.access, child.role, child.task_id)
        corrected = runtime.prepare_turn(self.roles, self.prompts, self.session, self.access,
                                         child.role, child.objective, child.task_id, feedback=feedback)
        self.debit(corrected, 3)
        self.call("Analyst", "audit_program", program() | {"project_version": 1}, sequence=3)
        self.debit(self.frame(), 4)
        self.assertEqual(self.session.status()["attempts"], 4)
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.debit(lead, 5)
        self.assertNotIn("terminal", self.session.status())

    def test_same_role_concurrent_reservations_cannot_both_win(self):
        raw = self.raw(self.frame())
        def run(seq):
            try:
                return provider.reserve_request(self.session, "Lead", fingerprint(seq), raw)
            except Denied as error:
                return str(error)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run, [1, 2]))
        self.assertIn("no_progress", results)
        self.assertIn(next(v for v in results if v != "no_progress"), (1, "task_finished"))
        self.assertEqual(self.session.status()["attempts"], 1)

    def test_last_slot_is_not_consumed_by_an_old_cycle(self):
        frame = self.frame()
        self.debit(frame, 1)
        for n in range(2, 32):
            self.session.reserve("Analyst", fingerprint(n), fingerprint([n]))
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.debit(frame, 32)
        report = self.journal.read_terminal("isolated")
        self.assertEqual((report["attempts"], report["terminal"]), (31, "blocked"))
        self.assertEqual(report["stop"]["refused_sequence"], 32)
