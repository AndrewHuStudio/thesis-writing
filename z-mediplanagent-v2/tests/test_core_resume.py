"""Offline protocol fixtures. Exercise the runtime, native tools and SQLite without sending requests."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.launch import assemble
from core.authority import Permissions
from core.data import Denied, decode, encode
from core.disclosure import policies
from core.handoff import delegation_goals
from core.host import MODEL
from core.provider import body, reserve_request
from core.runtime import collaborate
from core.store import Journal


def call(name, **args):
    return {"type": "function", "function": {"name": name, "arguments": encode(args).decode()}}


def missing_draft():
    from test_core_feedback import capacity
    return call("audit_program", project_version=1, draft_version=1, rooms=capacity(2)["rooms"])


class ProtocolCase(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / "workspace/temp"
        root.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=root)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local.sqlite"
        self.roles, self.catalog, self.prompts = assemble()
        self.goal = "内科、外科门诊。"
        self.project = dict(commission=self.goal, source_sha256=sha256(self.goal.encode()).hexdigest())
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("read_commission",)}, False)
        self.inputs = []
        self.round = 0
        self.revision = 0

    def delegate(self, role="Analyst"):
        goals = delegation_goals(self.roles["Lead"], self.grant.tools)
        index = -1 if "read_commission" in self.grant.tools[role] else 0
        return call("delegate", role=role, goal=goals[role][index])

    def run_round(self, limit, *responses, supplements=None, token_pause=None, usage=None, pause_file=None):
        self.round += 1
        journal = Journal(self.path, pause_file=pause_file)
        session = journal.begin("job", f"round{self.round}", "resume" if self.revision else "run",
                                self.revision, {"project": self.project}, limit, supplements=supplements,
                                permissions=self.grant, token_pause=token_pause)
        current = session.snapshot(("project",), ()).data["project"]
        wires = policies(self.roles, self.prompts, self.grant, current, reads=session.reads)
        replies = iter(responses)

        def complete(role, attempt, messages, tools):
            raw = body(MODEL, messages, tools, policy=wires[role])
            seq = reserve_request(session, role, attempt, raw)
            if usage is not None:
                session.record(seq, usage=usage)
            context = decode(decode(raw)["messages"][1]["content"])
            self.inputs.append((role, context, [t["function"]["name"] for t in tools]))
            calls = next(replies)
            message = dict(role="assistant", content="done",
                           tool_calls=[dict(item, id=str(i)) for i, item in enumerate(calls)])
            return seq, {"choices": [dict(message=message, finish_reason="tool_calls" if calls else "stop")]}

        try:
            return collaborate(self.roles, self.prompts, self.goal, session, self.grant, session.status, complete)
        finally:
            self.revision = session.status()["revision"]
            session.close()


class Resume(ProtocolCase):
    def test_continue_delegated_role_before_lead_without_repeating_debit(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        parent = self.inputs[0][1]["task"]
        report = self.run_round(8, [], [])
        self.assertEqual([r for r, _, _ in self.inputs], ["Lead", "Analyst", "Lead"])
        self.assertEqual(report["task"], parent)
        child, lead = self.inputs[1][1], self.inputs[2][1]
        self.assertEqual(lead["receipts"][0]["task"], child["task"])
        self.assertEqual(lead["receipts"][0]["status"], "no_publication")
        self.assertEqual(lead["task"], parent)
        usage = Journal(self.path).usage("job")
        self.assertEqual(usage["by_role"], {"Lead": 2, "Analyst": 1})
        self.assertIsNone(usage["terminal"])

    def test_read_receipt_survives_and_already_read_tool_stays_hidden(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(2, [self.delegate()], [call("read_commission")])
        with Journal(self.path).transaction() as db:
            saved, = db.execute("SELECT payload FROM continuations").fetchone()
        self.assertNotIn(self.goal.encode(), saved)
        self.run_round(4, [], [])
        role, context, tools = self.inputs[2]
        self.assertEqual((role, context["task"]), ("Analyst", self.inputs[1][1]["task"]))
        self.assertNotIn("read_commission", tools)
        self.assertEqual(context["receipts"][0]["status"], "ok")

    def test_multiple_pauses_preserve_knowledge_chain_without_caching_text(self):
        from shared.knowledge import ROOT, read_many, search
        if not (ROOT / "active.json").is_file():
            self.skipTest("local knowledge not installed")
        query = "编制床位数与日门诊量"
        hits = search(query)
        if not hits:
            self.skipTest("required edition is absent")
        key = hits[0]["id"]
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": (
            "read_commission", "search_knowledge", "read_evidence", "report_planning_gaps")},
            False, "role_context_and_tools", (key,), "gaps")
        for action in (self.delegate(), call("search_knowledge", query=query), call("read_evidence", id=key)):
            with self.assertRaisesRegex(Denied, "limit_reached"):
                self.run_round(1, [action])
        with Journal(self.path).transaction() as db:
            payload, = db.execute("SELECT payload FROM continuations").fetchone()
        self.assertNotIn(key.encode(), payload)
        self.assertNotIn(read_many([key])[key]["text"].encode(), payload)
        self.run_round(3, [call("report_planning_gaps", gaps=["daily"])])
        receipt = Journal(self.path).read_terminal("job")
        self.assertEqual((receipt["terminal"], receipt["attempts"]), ("gaps_reported", 4))
        self.assertEqual(receipt["feedback"]["gaps"], ["daily"])
        self.assertEqual([r for r, _, _ in self.inputs], ["Lead", "Analyst", "Analyst", "Analyst"])
        self.assertEqual(self.inputs[3][1]["receipts"][0]["evidence"]["id"], key)
        self.assertEqual(len({item["task"] for _, item, _ in self.inputs[1:]}), 1)

    def test_cannot_reassign_on_changed_grant_then_can_resume_with_fresh_expiry(self):
        from dataclasses import replace
        from time import time
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        original = self.grant
        self.grant = replace(original, tools={"Lead": ("delegate",), "Layout": ("read_commission",)})
        with self.assertRaisesRegex(Denied, "resume_scope_changed"):
            self.run_round(4)
        self.assertEqual(len(self.inputs), 1)
        self.grant = replace(original, expires=int(time()) + 60)
        self.run_round(4, [], [])
        self.assertEqual(self.inputs[1][0], "Analyst")
        self.assertEqual(Journal(self.path).usage("job")["attempts"], 3)

    def test_partial_parallel_batch_never_repeats_the_finished_sibling(self):
        self.grant = Permissions(self.grant.tools | {"Topology": ("read_commission",)}, True)
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(2, [self.delegate(), self.delegate("Topology")], [])
        self.run_round(2, [], [])
        self.assertCountEqual([r for r, _, _ in self.inputs], ["Lead", "Lead", "Analyst", "Topology"])
        reports = self.inputs[-1][1]["receipts"]
        self.assertEqual([r["role"] for r in reports], ["Analyst", "Topology"])
        self.assertEqual({r["task"] for r in reports}, {row[1]["task"] for row in self.inputs[1:3]})
        self.assertEqual(Journal(self.path).usage("job")["attempts"], 4)

    def test_issue_still_visible_after_read_and_resume(self):
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("read_commission", "audit_program")},
                                 False, "role_context_tools_same_role_validation")
        update = missing_draft()
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(3, [self.delegate()], [update], [call("read_commission")])
        self.run_round(2, [], [])
        issue, = self.inputs[2][1]["receipts"]
        self.assertEqual(issue["key"], "draft")
        self.assertEqual(self.inputs[3][1]["receipts"][1:], [issue])

    def test_validation_correction_cannot_be_claimed_twice(self):
        self.grant = Permissions(self.grant.tools, False, "role_context_tools_same_role_validation")
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [call("delegate", role="Analyst")])
        with self.assertRaisesRegex(Denied, "invalid_arguments"):
            self.run_round(2, [call("delegate", role="Analyst")])
        self.assertEqual(self.inputs[1][1]["validation"]["error"], "invalid_arguments")
        self.assertEqual(Journal(self.path).read_terminal("job")["terminal"], "blocked")

    def test_pause_marker_is_readable_without_exposing_task_and_clears_after_resume(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        journal = Journal(self.path)
        before = self.path.read_bytes()
        usage = journal.usage("job")
        self.assertEqual(usage["pause"], "admission_limit")
        self.assertNotIn(self.inputs[0][1]["task"], str(usage))
        self.assertEqual(before, self.path.read_bytes())
        self.run_round(2, [], [])
        self.assertNotIn("pause", journal.usage("job"))

    def test_corrupted_checkpoint_cannot_start_new_work(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        journal = Journal(self.path)
        with journal.transaction() as db:
            db.execute("UPDATE continuations SET payload=?", (encode({}),))
        with self.assertRaisesRegex(Denied, "invalid_continuation"):
            self.run_round(3)
        self.assertEqual(journal.usage("job")["attempts"], 1)

    def test_grant_order_is_not_a_permission_change(self):
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program", "read_commission")},
                                 False, evidence=("a" * 64, "b" * 64))
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        self.grant = Permissions({"Analyst": ("read_commission", "audit_program"), "Lead": ("delegate",)},
                                 False, evidence=tuple(reversed(self.grant.evidence)))
        self.run_round(2, [], [])
        self.assertEqual(self.inputs[1][0], "Analyst")

    def test_resume_cannot_drop_or_replace_the_reviewed_project_view(self):
        from dataclasses import replace
        from core.authority import design_review
        from core.data import fingerprint
        from core.project_view import commissioning
        from test_source_view import survey

        self.project = survey()
        self.goal = self.project["commission"]
        digest = fingerprint(commissioning(self.project, survey=True))
        _, original = design_review(self.catalog, project_view=digest)
        self.grant = original
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        for view in (None, "0"*64):
            self.grant = replace(original, project_view=view)
            with self.subTest(view=view), self.assertRaisesRegex(Denied, "resume_scope_changed"):
                self.run_round(2)
            self.assertEqual(Journal(self.path).usage("job")["attempts"], 1)
        self.grant = original
        self.run_round(2, [], [])
        self.assertEqual(self.inputs[1][0], "Analyst")

    def test_repeated_input_is_still_blocked_before_another_debit(self):
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program",)}, False)
        update = missing_draft()
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(3, [self.delegate()], [update], [update])
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.run_round(2)
        receipt = Journal(self.path).read_terminal("job")
        self.assertEqual(receipt["attempts"], 3)
        self.assertEqual(receipt["stop"], dict(reason="no_progress", role="Analyst",
                                               same_as=3, refused_sequence=4))

    def test_explicit_task_cap_never_creates_a_resumable_pause(self):
        cap = 5
        journal = Journal(self.path)
        prior = journal.begin("job", "prior", "run", 0, {"project": self.project}, cap, task_limit=cap)
        try:
            for i in range(cap - 1):
                prior.reserve("Lead", str(i), "offline")
            self.revision = prior.status()["revision"]
        finally:
            prior.close()
        self.run_round(1, [self.delegate()])
        usage = journal.usage("job")
        self.assertEqual((usage["terminal"], usage["attempts"]), ("limit_reached", cap))
        self.assertNotIn("pause", usage)
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.run_round(1)

    def test_user_pause_before_first_debit_preserves_work(self):
        flag = self.path.parent / "PAUSE"
        flag.touch()
        with self.assertRaisesRegex(Denied, "user_pause"):
            self.run_round(40, pause_file=flag)
        self.assertEqual(Journal(self.path).usage("job")["pause"], "user_pause")
        self.assertFalse(self.inputs)
        flag.unlink()
        self.run_round(40, [], pause_file=flag)
        self.assertEqual(len(self.inputs), 1)

    def test_token_pause_resumes_the_original_child(self):
        with self.assertRaisesRegex(Denied, "token_pause"):
            self.run_round(40, [self.delegate()], token_pause=500, usage=dict(total_tokens=501))
        self.assertEqual(Journal(self.path).usage("job")["pause"], "token_pause")
        self.run_round(40, [], [])
        self.assertEqual([r for r, _, _ in self.inputs], ["Lead", "Analyst", "Lead"])

    def test_token_only_admission_retains_ledger_and_resumes_child_without_a_count(self):
        with self.assertRaisesRegex(Denied, "token_pause"):
            self.run_round(None, [self.delegate()], token_pause=500, usage=dict(total_tokens=501))
        usage = Journal(self.path).usage("job")
        self.assertEqual(usage["admissions"], [dict(allowance=None, token_pause=500, reserved=1, active=False)])
        self.assertNotIn("task_limit", usage)
        self.run_round(None, [], [], token_pause=700, usage=dict(total_tokens=250))
        self.assertEqual([r for r, _, _ in self.inputs], ["Lead", "Analyst", "Lead"])
        self.assertEqual(Journal(self.path).usage("job")["attempts"], 3)

    def test_token_only_pauses_on_missing_usage_before_the_next_debit(self):
        with self.assertRaisesRegex(Denied, "usage_unknown"):
            self.run_round(None, [self.delegate()], token_pause=500)
        usage = Journal(self.path).usage("job")
        self.assertEqual((usage["pause"], usage["attempts"]), ("usage_unknown", 1))

    def test_missing_usage_never_counts_as_free_and_second_pause_keeps_child(self):
        with self.assertRaisesRegex(Denied, "usage_unknown"):
            self.run_round(40, [self.delegate()], token_pause=100)
        journal = Journal(self.path)
        self.assertEqual(journal.usage("job")["pause"], "usage_unknown")
        flag = self.path.parent / "PAUSE"
        flag.touch()
        with self.assertRaisesRegex(Denied, "user_pause"):
            self.run_round(40, pause_file=flag)
        self.assertEqual(journal.usage("job")["attempts"], 1)
        self.assertEqual(journal.usage("job")["pause"], "user_pause")
        flag.unlink()
        self.run_round(40, [], [], pause_file=flag)
        self.assertEqual([r for r, _, _ in self.inputs], ["Lead", "Analyst", "Lead"])

    def test_draft_survives_two_reopens_and_returns_to_lead_once(self):
        from test_agents_batches import staged
        from test_core_outbound import specimen
        self.project = specimen()
        self.goal = self.project["commission"]
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program",)},
                                 False, "role_context_tools_same_role_validation")
        initial, rooms = staged()
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(2, [self.delegate()], [call("audit_program", **initial)])
        self.assertEqual(self.revision, 2)
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [call("audit_program", project_version=1, draft_version=1, rooms=rooms[:1])])
        self.assertEqual(self.revision, 3)
        self.run_round(2, [], [])
        lead = self.inputs[-1][1]
        self.assertEqual(lead["receipts"][0]["published"], {"draft": 2})
        self.assertEqual(lead["versions"]["draft"], 2)
        self.assertEqual(lead["data"]["draft"]["rooms"], rooms[:1])
        self.assertNotIn("details", lead["receipts"][0])
        self.assertEqual(self.revision, 3)

    def test_changed_document_revision_cannot_reuse_saved_work(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        journal = Journal(self.path)
        session = journal.begin("job", "other", "resume", 1, {"project": self.project}, 2)
        try:
            self.revision = session.publish(session.snapshot((), ("revision",)), {"revision": {"id": 1}})
        finally:
            session.close()
        with self.assertRaisesRegex(Denied, "stale_continuation"):
            self.run_round(3)
        self.assertEqual(journal.usage("job")["attempts"], 1)
