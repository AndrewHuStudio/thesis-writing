"""Reviewed Analyst turns keep verified workload facts while correcting a proposal."""
from dataclasses import replace

from app.launch import launch
from core.authority import design_review
from core.budget import PauseRequested
from core.store import Journal
from test_commission_tables import SCALE, SCENES, USES
from test_core_resume import ProtocolCase, call
from test_source_view import survey


def demand(department=None):
    proposals = [dict(department=department, hours=8, minutes=15)] if department else []
    return [call("plan_demand", proposals=proposals)]


class PlanningMemory(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.goal = "\n".join((SCALE, USES, SCENES))
        self.project = survey(self.goal)
        preview = launch("check", {"project": self.project}, design=True)
        _, grant = design_review(self.catalog, project_view=preview["scope_preview"]["project_view"])
        self.grant = replace(grant, autonomous=True)

    def run_design(self, *responses, limit=None):
        return self.run_round(limit, *responses, usage={"total_tokens": 1})

    def test_lead_uses_one_reviewed_copy_and_the_child_keeps_its_actual_objective(self):
        self.run_design([self.delegate()], [], [])
        lead, child, returned = [ctx for _, ctx, _ in self.inputs]
        for turn in (lead, returned):
            self.assertEqual(turn["data"]["project"]["commission"], self.goal)
            self.assertNotIn(self.goal, turn["goal"])
            self.assertIn("data.project.commission", turn["goal"])
        self.assertIn("任务书", child["goal"])

    def test_supplement_starts_a_new_analysis_instead_of_replaying_old_assumptions(self):
        from core.data import fingerprint
        self.run_design([self.delegate()], demand("儿科"),
                        [call("report_planning_gaps", gaps=["service_rate"])], [call("wait_for_supplement")])
        addition = [dict(version=2, text="授权设计方自主估算开诊时长和服务效率，注明待核。")]
        self.grant = replace(self.grant, supplements=fingerprint(addition))
        self.run_round(None, [self.delegate()], demand(), [], [], supplements=addition, usage={"total_tokens": 1})
        fresh = self.inputs[5][1]
        self.assertNotIn("planning", fresh)
        self.assertEqual(fresh["data"]["project"]["supplements"], addition)
        self.assertEqual(self.inputs[6][1]["receipts"][0]["planning"]["project_version"], 2)

    def test_a_second_design_assignment_reuses_only_the_verified_analysis(self):
        from core.handoff import delegation_goals
        next_goal = delegation_goals(self.roles["Lead"], self.grant.tools)["Analyst"][1]
        self.run_design([self.delegate()], demand("儿科"), [],
                        [call("delegate", role="Analyst", goal=next_goal)], [], [])
        first, parent, second = [ctx for _, ctx, _ in self.inputs[2:5]]
        self.assertNotIn("planning", parent)
        self.assertNotEqual(first["task"], second["task"])
        self.assertNotIn("receipts", second)
        self.assertEqual(second["planning"], first["receipts"][0]["planning"])

    def test_revision_passes_a_verified_topic_without_forwarding_private_prose(self):
        from test_core_feedback import capacity
        revision = call("request_revision", target="Analyst", source="draft", source_version=1,
                        topic="area", reason="本地说明不得随回执发送", affected=["r"])
        self.run_design([self.delegate()], [call("audit_program", **capacity(2))], [],
                        [revision], [self.delegate()], [], [])
        assigned = self.inputs[5][1]["data"]["revision"]
        self.assertEqual((assigned["target"], assigned["topic"], assigned["affected"]),
                         ("Analyst", "area", ["r"]))
        self.assertNotIn("reason", assigned)

    def test_bad_proposal_preserves_analysis_across_pause_without_leaking_to_lead(self):
        with self.assertRaises(PauseRequested) as pause:
            self.run_design([self.delegate()], demand(), demand("无此科室"), limit=3)
        self.assertEqual(pause.exception.reason, "admission_limit")
        prior = self.inputs[2][1]
        self.assertNotIn("planning", prior)
        self.run_design(demand("儿科"), [], [])
        correction, accepted, lead = [context for _, context, _ in self.inputs[3:]]
        self.assertEqual(correction["receipts"][0]["issues"], ["unknown_department"])
        self.assertEqual(correction["planning"], prior["receipts"][0]["planning"])
        self.assertNotIn("无此科室", str(correction))
        self.assertEqual(accepted["receipts"][0]["planning"]["departments"][0]["department"], "儿科")
        self.assertNotIn("planning", accepted)
        self.assertNotIn("planning", lead)
        self.assertEqual(Journal(self.path).usage("job")["attempts"], 6)

    def test_rereading_after_a_rejection_keeps_the_issue_and_allows_correction(self):
        self.run_design([self.delegate()], demand(), demand("无此科室"), demand(), demand("儿科"), [], [])
        reread = self.inputs[4][1]["receipts"]
        self.assertEqual(reread[0]["planning"], self.inputs[2][1]["receipts"][0]["planning"])
        self.assertEqual(reread[1]["issues"], ["unknown_department"])
        self.assertEqual(len(self.inputs[5][1]["receipts"]), 1)

    def test_no_progress_guard_still_rejects_repeated_empty_reads(self):
        with self.assertRaises(PauseRequested) as pause:
            self.run_design([self.delegate()], demand(), demand())
        self.assertEqual(pause.exception.reason, "no_progress")
        self.assertEqual(Journal(self.path).usage("job")["attempts"], 3)

    def test_failed_save_preserves_last_successful_trial_instead_of_recomputing_it(self):
        failed = [call("audit_program", project_version=1, draft_version=4, rooms=[
            dict(department="儿科", function="接诊", id="a", name="接诊", access=["patient"],
                 positions=1, min_area=10, max_area=15)])]
        self.run_design([self.delegate()], demand("儿科"), failed, [], [])
        correction = self.inputs[3][1]
        self.assertEqual(correction["planning"], self.inputs[2][1]["receipts"][0]["planning"])
        self.assertEqual(correction["planning"]["departments"][0]["scenario"]["assumptions"]["hours"], 8)
        self.assertEqual(correction["versions"]["draft"], 0)

    def test_partial_save_keeps_trial_questions_and_current_deficits_after_another_tool(self):
        from test_partial_basis import workload
        args = workload()
        args["basis"]["departments"].pop()
        self.run_design([self.delegate()], demand(), [call("audit_program", **args)],
                        demand("无此科室"), [], [])
        trial, saved, failed, lead = [ctx for _, ctx, _ in self.inputs[2:]]
        questions = trial["receipts"][0]["planning"]["open_categories"]
        self.assertIn("service_rate", questions)
        for turn in (saved, failed):
            self.assertEqual(turn["planning"]["open_categories"], questions)
            self.assertEqual(turn["versions"]["draft"], 1)
        self.assertEqual(failed["receipts"][0]["issues"], ["unknown_department"])
        review = failed["data"]["draft"]["pending_review"]
        self.assertIn(dict(path="basis.daily", code="total_mismatch", difference=-64), review["details"])
        self.assertNotIn("pending_review", lead["data"]["draft"])

    def test_trials_survive_work_on_another_department_and_a_fresh_commission_read(self):
        revised = [call("plan_demand", proposals=[dict(department="儿科", hours=9, minutes=12)])]
        self.run_design([self.delegate()], demand("儿科"), demand("内科"), demand(), revised, [], [])
        child, both, correction, parent = [ctx for _, ctx, _ in self.inputs[3:]]
        self.assertEqual([r["department"] for r in child["prior_trials"]], ["儿科"])
        self.assertEqual({r["department"]: r["scenario"]["assumptions"]["hours"] for r in both["prior_trials"]},
                         {"内科": 8, "儿科": 8})
        self.assertEqual([r["department"] for r in correction["prior_trials"]], ["内科"])
        latest = correction["receipts"][0]["planning"]["departments"]
        self.assertEqual(latest[0]["scenario"]["assumptions"]["hours"], 9)
        self.assertNotIn("prior_trials", parent)
