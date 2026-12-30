"""Exercise autonomous feedback checks between versioned, partial room batches."""
from dataclasses import replace

from core.authority import design_review
from core.budget import PauseRequested
from core.data import fingerprint
from core.monitor import signature
from core.store import Journal
from test_analyst_room_batches import first_batch, room_batch, waiting_batch
from test_commission_coverage import ZONES
from test_commission_tables import USES
from test_core_feedback import trip
from test_core_resume import ProtocolCase, call
from test_source_view import survey


class RoomProgress(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.review(USES)
        first = first_batch()
        first["basis"]["scope"] = [dict(department="诊疗", function="接诊", count=3, source="接诊")]
        self.initial = call("audit_program", **first)

    def review(self, commission):
        self.goal = commission
        self.project = survey(self.goal)
        _, grant = design_review(self.catalog, project_view=fingerprint(self.project))
        self.grant = replace(grant, autonomous=True)

    def test_new_waiting_room_advances_while_consultation_deficit_stays_open(self):
        fill = room_batch("诊疗", "接诊", 1, "接诊", "D", positions=1)
        self.run_round(None, [self.delegate()], [self.initial], [call("audit_program", **waiting_batch())],
                       [call("audit_program", project_version=1, draft_version=2, room_batches=[fill])],
                       [call("publish_brief", **(trip("W001", "C001") | {"draft_version": 3}))], [])
        before, after = [turn[1]["data"]["draft"] for turn in self.inputs[2:4]]
        self.assertEqual([row["name"] for row in before["unlisted_functions"]], ["等候"])
        self.assertEqual(after["unlisted_functions"], [])
        self.assertEqual(before["room_shortfalls"], [dict(scope_index=0, missing=1)])
        self.assertEqual(after["room_shortfalls"], before["room_shortfalls"])
        self.assertEqual([r["id"] for r in self.inputs[-1][1]["data"]["brief"]["rooms"]],
                         ["C001", "C002", "W001", "D001"])
        self.assertEqual(Journal(self.path).usage("job")["monitor"]["interruptions"], [])

    def test_repeating_an_already_covered_use_does_not_bypass_feedback(self):
        extra = room_batch("另一区", "等候", 1, "等候", "W2")
        with self.assertRaisesRegex(PauseRequested, "unresolved_feedback"):
            self.run_round(None, [self.delegate()], [self.initial], [call("audit_program", **waiting_batch())],
                           [call("audit_program", project_version=1, draft_version=2, room_batches=[extra])])
        report = Journal(self.path).usage("job")
        self.assertEqual(report["attempts"], 4)
        self.assertEqual(report["monitor"]["trigger"]["same_as"], 3)
        self.assertEqual(report["monitor"]["last_progress"]["sequence"], 3)

    def test_waiting_room_in_wrong_department_does_not_count_as_coverage(self):
        self.review("门诊应提供接诊、医技组等候。")
        with self.assertRaisesRegex(PauseRequested, "unresolved_feedback"):
            self.run_round(None, [self.delegate()], [self.initial], [call("audit_program", **waiting_batch())])
        report = Journal(self.path).usage("job")
        self.assertEqual(report["attempts"], 3)
        self.assertEqual(report["monitor"]["trigger"]["same_as"], 2)

    def test_two_waiting_rooms_cover_different_source_zones_before_consultations_finish(self):
        self.review(ZONES)
        first = room_batch("内科", "等候", 1, "等候", "W")
        second = room_batch("儿科", "等候", 1, "等候", "K")
        self.run_round(None, [self.delegate()], [self.initial],
                       [call("audit_program", project_version=1, draft_version=1, room_batches=[first])],
                       [call("audit_program", project_version=1, draft_version=2, room_batches=[second])], [], [])
        last = self.inputs[4][1]["data"]["draft"]
        self.assertEqual(last["unlisted_functions"], [])
        self.assertEqual(last["room_shortfalls"], [dict(scope_index=0, missing=1)])
        self.assertEqual(Journal(self.path).usage("job")["monitor"]["interruptions"], [])

    def test_same_correction_with_different_planning_facts_is_a_new_state(self):
        def state(hours, version):
            planning = dict(project_version=version, departments=[dict(department="诊疗", facts=dict(hours=hours))])
            context = dict(goal="核对工位", data=dict(project=self.project), planning=planning)
            error = dict(name="plan_demand", category="invalid_proposal", issues=["unknown_department"])
            return signature("Analyst", context, [error], [])[0]

        self.assertNotEqual(state(8, 1), state(10, 1))
        self.assertEqual(state(8, 1), state(8, 2))

    def test_explicit_commission_count_credits_only_the_requested_quantity(self):
        self.review(USES + "\n必须设等候2间。")
        second = room_batch("二区", "等候", 1, "等候", "W2")
        third = room_batch("三区", "等候", 1, "等候", "W3")
        with self.assertRaisesRegex(PauseRequested, "unresolved_feedback"):
            self.run_round(None, [self.delegate()], [self.initial], [call("audit_program", **waiting_batch())],
                           [call("audit_program", project_version=1, draft_version=2, room_batches=[second])],
                           [call("audit_program", project_version=1, draft_version=3, room_batches=[third])])
        report = Journal(self.path).usage("job")
        self.assertEqual(report["attempts"], 5)
        self.assertEqual(report["monitor"]["trigger"]["same_as"], 4)
        self.assertEqual(report["monitor"]["last_progress"]["sequence"], 4)
