"""Serial design protocol with real tools, in-memory replies and an isolated journal."""
from dataclasses import replace

from core.authority import design_review
from core.budget import PauseRequested
from core.data import Denied, decode
from core.disclosure import policies
from core.store import Journal
from shared.geometry import unresolved_summary
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_core_resume import ProtocolCase, call
from test_tools_medigraph import semantics


class LayoutReview(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.project = specimen()
        self.goal = self.project["commission"]
        self.grant = replace(design_review(self.catalog)[1], autonomous=True)
        self.program = capacity(2)
        self.program["rooms"][0]["min_side"] = 3.0001

    def publish_and_solve(self, v=1):
        topology = organization() | dict(brief_version=v, predictions_version=v)
        return [[call("publish_brief", draft_version=v, journeys=trip("l", "r")["journeys"])],
                [self.delegate("Topology")],
                [call("predict_access", brief_version=v, method="Frequency", spaces=semantics())],
                [call("publish_topology", **topology)], [self.delegate("Layout")],
                [call("solve_layout", brief_version=v, topology_version=v, rationale="核对场地与接面")]]

    def start(self):
        return [[self.delegate()], [call("audit_program", **self.program)], *self.publish_and_solve()]

    def review(self, target="Analyst", affected=None):
        return [call("request_revision", source="layout", source_version=1, target=target,
                     affected=affected or ["r"], reason="核对当前表达与规划假设，不削弱要求")]

    def test_representation_review_crosses_pause_and_only_revised_inputs_can_be_solved(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(9, *self.start(), self.review())
        lead = self.inputs[8][1]
        report = lead["data"]["layout"]
        self.assertEqual((report["status"], report["blocked"], report["candidates"]), ("unknown", False, []))
        issue, = report["conflicts"]
        self.assertEqual(issue, dict(code="submillimetre_coordinate", owner="Layout", category="representation"))
        self.assertNotIn("measurements", report)
        self.assertNotIn("select_candidate", self.inputs[8][2])
        room = self.program["rooms"][0] | {"min_side": 3.001}
        change = call("audit_program", draft_version=1, project_version=1, replace_ids=["r"], rooms=[room])
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(8, [self.delegate()], [change], *self.publish_and_solve(2))
        analyst = self.inputs[10][1]["data"]
        self.assertEqual(analyst["revision"]["unresolved"], issue)
        self.assertNotIn("conflict", analyst["revision"])
        self.assertEqual(analyst["draft"]["rooms"][0]["min_side"], 3.0001)
        self.assertNotIn("layout", self.inputs[12][1]["data"])
        journal = Journal(self.path)
        with journal.transaction() as db:
            docs = decode(db.execute("SELECT documents FROM jobs WHERE job='job'").fetchone()[0])
        candidate, = docs["layout"][1]["summary"]["candidates"]
        choice = dict(layout_version=2, candidate_id=candidate["candidate_id"])
        self.run_round(None, [call("inspect_candidate", **choice)],
                       [call("select_candidate", **choice, pending=candidate["pending"], reason="按新版复核")])
        final = self.inputs[-1][1]["data"]
        self.assertEqual(final["brief"]["rooms"][0]["min_side"], 3.001)
        self.assertEqual(final["layout"]["status"], "feasible")
        self.assertEqual(final["layout"]["topology_version"], 2)
        self.assertIn("select_candidate", self.inputs[-1][2])
        self.assertEqual(journal.usage("job")["attempts"], len(self.inputs))
        selected = journal.read_selection(journal.read_terminal("job")["receipt_id"], None)
        self.assertEqual(selected["selection"]["layout_version"], 2)
        self.assertEqual(selected["candidate"]["id"], candidate["candidate_id"])
        self.assertFalse(selected["selection"]["completed"])

    def test_search_exhaustion_reaches_lead_and_topology_without_a_false_proof(self):
        for room in self.program["rooms"]:
            room.pop("min_side", None)
            room.update(min_area=0.1, max_area=0.11)
        self.run_round(None, *self.start(), self.review("Topology", ["l", "r"]),
                       [self.delegate("Topology")], [], [])
        layout = self.inputs[8][1]["data"]["layout"]
        self.assertEqual(layout["status"], "unknown")
        issue, = layout["conflicts"]
        self.assertEqual((issue["category"], issue["code"], issue["attempts"]),
                         ("search", "attempt_limit", 6000))
        self.assertEqual(issue["deepest_placed"], 0)
        self.assertEqual(self.inputs[10][1]["data"]["revision"]["unresolved"], issue)
        self.assertEqual(self.inputs[-1][1]["versions"]["layout"], 1)
        self.assertNotIn("select_candidate", self.inputs[-1][2])
        self.assertIsNone(Journal(self.path).usage("job")["terminal"])

    def test_no_repair_authority_keeps_original_terminal_and_cannot_reopen(self):
        self.grant = replace(self.grant, repair=False)
        self.run_round(None, *self.start())
        journal = Journal(self.path)
        self.assertEqual(journal.read_terminal("job")["terminal"], "blocked")
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.run_round(None, [])

    def test_lead_cannot_assign_same_search_or_review_invented_rooms(self):
        with self.assertRaisesRegex(PauseRequested, "no_progress"):
            self.run_round(None, *self.start(), self.review("Layout"), self.review(affected=["absent"]))
        status = Journal(self.path).usage("job")
        self.assertEqual((status["state"], status["attempts"]), ("paused", 10))
        self.run_round(None, [call("report_blocked", reason="没有获准的替代路径")])
        for i in (9, 10):
            self.assertEqual(self.inputs[i][1]["receipts"][0]["category"], "revision_pending")
            self.assertNotIn("revision", self.inputs[i][1]["data"])
        self.assertEqual(Journal(self.path).usage("job")["terminal"], "blocked")

    def test_unchanged_search_is_not_an_available_delegation(self):
        self.run_round(None, *self.start(), [self.delegate("Layout")], [])
        self.assertEqual(self.inputs[9][0], "Lead")
        self.assertEqual(self.inputs[9][1]["validation"]["error"], "invalid_arguments")
        self.assertEqual(Journal(self.path).usage("job")["by_role"]["Layout"], 1)

    def test_raw_unresolved_details_must_not_escape_or_disagree(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(8, *self.start())
        session = Journal(self.path).begin("job", "local", "resume", self.revision, {"project": self.project},
                                           None, permissions=self.grant)
        self.addCleanup(session.close)
        report = session.snapshot(("layout",), ()).data["layout"]
        policy = policies(self.roles, self.prompts, self.grant, self.project)["Lead"]
        self.assertEqual(policy.document("layout", report)["status"], "unknown")
        issue, = report["summary"]["conflicts"]
        for bad in (dict(path="private"), dict(category="search"), dict(code="span_opening_conflict"),
                    dict(attempts=True), dict(owner="Topology")):
            altered = report["summary"] | dict(conflicts=[issue | bad])
            with self.subTest(bad=bad), self.assertRaisesRegex(Denied, "disclosure_denied"):
                policy.document("layout", report | {"summary": altered})
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            replace(policy, permissions=replace(self.grant, autonomous=False)).document("layout", report)

    def test_private_unsupported_field_and_verification_failure_are_distinct(self):
        raw = dict(owner="Layout", code="rooms.private.unsupported_field.raw", category="representation")
        self.assertEqual(unresolved_summary(raw, {}), dict(owner="Layout", code="unsupported_geometry",
                                                          category="representation"))
        self.assertIsNone(unresolved_summary(dict(owner="Layout", code="verification_failed"), {}))
        self.assertIsNone(unresolved_summary(dict(owner="Layout", code="attempt_limit"), {}))
        budget = dict(owner="Layout", code="room_budget")
        self.assertEqual(unresolved_summary(budget, {}), budget | {"category": "search"})
        self.assertEqual(unresolved_summary(budget, dict(attempts=10, deepest_placed=3)),
                         budget | dict(category="search", attempts=10, deepest_placed=3))
