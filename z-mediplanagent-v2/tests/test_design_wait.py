"""Protocol-level design waits, using the native journal and no external service."""
from dataclasses import replace

from core.authority import _permissions, design_review
from core.data import Denied, decode, encode, fingerprint
from core.project_view import commissioning
from core.store import Journal
from test_core_feedback import capacity, trip
from test_core_resume import ProtocolCase, call
from test_source_view import survey


class DesignWait(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.project = survey("应提供接诊、等候。")
        self.goal = self.project["commission"]
        self.digest = fingerprint(commissioning(self.project, survey=True))
        _, permissions = design_review(self.catalog, project_view=self.digest)
        self.grant = replace(permissions, autonomous=True)
        self.journal = Journal(self.path)
        self.additions = [dict(version=2, text="诊疗日量64。")]

    def gaps(self):
        return [call("report_planning_gaps", gaps=["first_peak", "hours"])]

    def wait(self):
        self.run_round(None, [self.delegate()], self.gaps(), [call("wait_for_supplement")])
        return self.journal.usage("job")

    def test_lead_confirms_current_receipt_new_project_retires_draft_and_brief(self):
        self.run_round(None, [self.delegate()], [call("audit_program", **capacity(2))],
                       [call("publish_brief", **trip("l", "r"))], [self.delegate()],
                       self.gaps(), [call("wait_for_supplement")])
        before = self.journal.usage("job")
        self.assertEqual(before["state"], "waiting_user")
        self.assertIsNone(before["terminal"])
        self.assertEqual(before["feedback"]["gaps"], ["first_peak", "hours"])
        self.assertEqual(before["feedback"]["confirmed_by"], "Lead")
        self.assertEqual(before["feedback"]["source_sequence"], 5)
        self.assertNotIn("wait_for_supplement", self.inputs[0][2])
        self.assertIn("wait_for_supplement", self.inputs[5][2])
        self.assertEqual(before["attempts"], 6)
        with self.assertRaisesRegex(Denied, "waiting_user"):
            self.run_round(None)
        self.assertEqual(self.journal.usage("job"), before)
        self.grant = replace(self.grant, supplements=fingerprint(self.additions))
        self.run_round(None, [self.delegate()], [call("audit_program", **dict(capacity(2), project_version=2))],
                       [call("publish_brief", **dict(trip("l", "r"), draft_version=2))], [],
                       supplements=self.additions)
        for role, view, tools in self.inputs[6:8]:
            self.assertEqual(view["versions"]["project"], 2)
            self.assertEqual(view["data"], {"project": self.project | dict(supplements=self.additions)})
            self.assertNotIn("wait_for_supplement", tools)
        self.assertEqual(self.inputs[-1][1]["data"]["brief"]["project_version"], 2)
        self.assertEqual(self.inputs[-1][1]["versions"]["brief"], 2)
        self.assertEqual(self.journal.usage("job")["attempts"], 10)

    def test_old_grants_and_unsubstantiated_wait_are_rejected(self):
        legacy, _ = design_review(self.catalog)
        self.assertNotIn("wait_for_supplement", legacy["tools"]["Lead"])
        legacy["tools"]["Lead"].append("wait_for_supplement")
        with self.assertRaises(Denied):
            _permissions(legacy, self.catalog)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.run_round(None, [call("wait_for_supplement")])
        self.assertEqual(self.journal.usage("job")["state"], "sealed")

    def test_wait_can_follow_a_pause_at_the_delegation_boundary(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(2, [self.delegate()], self.gaps())
        self.run_round(None, [call("wait_for_supplement")])
        self.assertEqual(self.journal.usage("job")["state"], "waiting_user")

    def test_no_specialist_can_wait_or_issue_the_confirmation_on_behalf_of_lead(self):
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.run_round(None, [self.delegate()], [call("wait_for_supplement")])
        self.assertNotIn("wait_for_supplement", self.inputs[1][2])
        self.assertEqual(self.journal.usage("job")["state"], "sealed")

    def test_changed_projection_or_unsafe_supplement_does_not_consume_the_wait(self):
        before = self.wait()
        for digest, text in ((None, "诊疗日量64。"), ("0"*64, "诊疗日量64。"), (self.digest, "联系人王某。")):
            additions = [dict(version=2, text=text)]
            self.grant = replace(self.grant, project_view=digest, supplements=fingerprint(additions))
            with self.subTest(digest=digest), self.assertRaises(Denied):
                self.run_round(None, [], supplements=additions)
            self.assertEqual(self.journal.usage("job"), before)

    def test_exhausted_explicit_task_limit_seals_instead_of_inviting_an_impossible_resume(self):
        session = self.journal.begin("job", "prior", "run", 0, {"project": self.project},
                                     None, task_limit=3, permissions=self.grant)
        self.revision = session.status()["revision"]
        session.close()
        final = self.wait()
        self.assertEqual((final["state"], final["terminal"]), ("sealed", "gaps_reported"))
        self.assertEqual(self.journal.read_terminal("job")["feedback"]["source_sequence"], 2)

    def test_lead_cannot_supply_or_change_the_list_of_gaps(self):
        self.run_round(None, [self.delegate()], self.gaps(), [call("wait_for_supplement", gaps=["daily"])],
                       [call("wait_for_supplement")])
        usage = self.journal.usage("job")
        self.assertEqual(usage["steps"][-2]["outcome"], "validation")
        self.assertEqual(usage["feedback"]["gaps"], ["first_peak", "hours"])

    def test_another_assignment_removes_the_wait_choice(self):
        audit = next(d for d in self.roles["Lead"].delegations if d.tools == ("audit_program",))
        self.run_round(None, [self.delegate()], self.gaps(), [call("delegate", role="Analyst", goal=audit.goal)],
                       [], [])
        self.assertIn("wait_for_supplement", self.inputs[2][2])
        self.assertNotIn("wait_for_supplement", self.inputs[-1][2])

    def test_tampering_with_the_confirmed_analyst_record_invalidates_the_wait(self):
        self.wait()
        with self.journal.transaction() as db:
            raw, = db.execute("SELECT summary FROM attempt_steps WHERE job='job' AND sequence=2").fetchone()
            changed = decode(raw) | {"gaps": ["daily"]}
            db.execute("UPDATE attempt_steps SET summary=? WHERE job='job' AND sequence=2", (encode(changed),))
        with self.assertRaisesRegex(Denied, "receipt_mismatch|invalid_gap_receipt"):
            self.journal.usage("job")
