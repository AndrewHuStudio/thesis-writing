"""Exercise the installed roles' tool boundary and journal in an isolated protocol test."""
from dataclasses import replace

from core.authority import design_review
from core.budget import PauseRequested
from core.contracts import Result
from core.data import Denied
from core.dialogue import REPLY_GOALS
from core.store import Journal
from test_agents_integration import legacy_topology, organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_core_resume import ProtocolCase, call
from test_tools_medigraph import semantics


class Negotiation(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.grant = replace(design_review(self.catalog)[1], autonomous=True)
        self.project = specimen()
        self.goal = self.project["commission"]
        self.pair = dict(project_version=1, brief_version=1, room_indices=[0, 1], topic="door")

    def reply(self, role):
        return [call("delegate", role=role, goal=REPLY_GOALS[role])]

    def message(self, to, kind, reply=None, **fields):
        args = self.pair | dict(to=to, kind=kind) | fields
        if reply:
            args["reply_to"] = reply
        return [call("discuss", **args)]

    def start(self):
        return [[self.delegate()], [call("audit_program", **capacity(2))],
                [call("publish_brief", **trip("l", "r"))], [self.delegate("Topology")],
                self.message("Layout", "propose")]

    def solve_first(self):
        return [[self.delegate("Layout")],
                [call("solve_layout", brief_version=1, topology_version=1, rationale="复核通行")]]

    def test_counter_changes_the_option_not_the_original_rooms_across_a_pause(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(7, *self.start(), self.reply("Layout"),
                           self.message("Topology", "counter", 5, option="controlled_door", basis="access"))
        state = Journal(self.path).usage("job")["coordination"]
        self.assertEqual(state["pending"], [7])
        self.assertEqual(state["messages"][-1]["option"], "controlled_door")
        self.run_round(None, self.reply("Topology"), self.message("Layout", "agree", 7), [])
        status = Journal(self.path).usage("job")
        self.assertEqual(status["coordination"]["pending"], [])
        self.assertEqual(status["coordination"]["decisions"], [9])
        self.assertEqual(status["coordination"]["lead_review"], [])
        self.assertEqual(self.inputs[8][1]["discussion"][-1]["basis"], "access")
        self.assertEqual(self.inputs[-1][1]["versions"]["topology"], 0)
        self.assertEqual(status["revision"], 3)

    def test_disagreement_can_be_followed_by_a_different_offer_and_consent(self):
        adopted = organization()
        adopted["links"][0].update(kind="controlled_door")
        self.run_round(None, *self.start(), self.reply("Layout"),
                       self.message("Topology", "disagree", 5, basis="separation"),
                       self.reply("Topology"),
                       self.message("Layout", "counter", 7, option="controlled_door", basis="access"),
                       self.reply("Layout"), self.message("Topology", "agree", 9),
                       [self.delegate("Topology")],
                       [call("predict_access", brief_version=1, spaces=semantics())],
                       [call("publish_topology", **adopted)], *self.solve_first(), [])
        self.assertNotIn("select_candidate", self.inputs[7][2])
        self.assertNotIn("select_candidate", self.inputs[11][2])
        self.assertIn("select_candidate", self.inputs[-1][2])
        state = Journal(self.path).usage("job")["coordination"]
        self.assertEqual(state["lead_review"], [])
        self.assertEqual(state["awaiting_implementation"], [])

    def test_cyclic_counter_does_not_reopen_the_original_offer(self):
        with self.assertRaisesRegex(PauseRequested, "repeated_discussion"):
            self.run_round(None, *self.start(), self.reply("Layout"),
                           self.message("Topology", "counter", 5, option="controlled_door", basis="access"),
                           self.reply("Topology"), self.message("Layout", "counter", 7, option="door", basis="journey"))
        report = Journal(self.path).usage("job")
        self.assertEqual(report["coordination"]["pending"], [7])
        self.assertEqual(report["attempts"], 9)
        self.assertEqual(len(report["coordination"]["messages"]), 2)

    def test_counter_is_not_a_free_text_channel_or_room_reassignment(self):
        with self.assertRaisesRegex(Denied, "invalid_discussion"):
            self.run_round(None, *self.start(), [self.delegate("Layout")],
                           self.message("Topology", "counter", 5, option="wall", basis="interface",
                                        room_indices=[1, 0]))
        self.assertEqual(Journal(self.path).usage("job")["coordination"]["pending"], [5])

    def test_invented_basis_is_rejected_without_leaking_the_argument(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(7, *self.start(), self.reply("Layout"),
                           self.message("Topology", "counter", 5, option="wall", basis="private@example.invalid"))
        report = Journal(self.path).usage("job")
        self.assertEqual(report["steps"][-1]["reason"], "invalid_arguments")
        self.assertEqual(report["coordination"]["pending"], [5])
        self.assertNotIn("private@example.invalid", str(report))

    def test_the_first_proposal_can_name_a_specific_non_default_relation(self):
        specific = self.message("Layout", "propose", option="indirect", basis="journey")
        self.run_round(None, *self.start()[:4], specific, self.reply("Layout"),
                       self.message("Topology", "counter", 5, option="door", basis="interface"),
                       self.reply("Topology"), self.message("Layout", "agree", 7), [])
        state = Journal(self.path).usage("job")["coordination"]
        self.assertEqual([m.get("option") for m in state["messages"]], ["indirect", "door", None])
        self.assertEqual(state["awaiting_implementation"], [9])

    def test_accepted_explicit_proposal_still_needs_a_matching_publication(self):
        self.run_round(None, *self.start()[:4], self.message("Layout", "propose", option="controlled_door"),
                       self.reply("Layout"), self.message("Topology", "agree", 5), [])
        self.assertNotIn("select_candidate", self.inputs[-1][2])
        self.assertEqual(Journal(self.path).usage("job")["coordination"]["awaiting_implementation"], [7])

    def dispute(self):
        return [*self.start(), self.reply("Layout"),
                self.message("Topology", "counter", 5, option="controlled_door", basis="access"),
                self.reply("Topology"), self.message("Layout", "escalate", 7, basis="journey")]

    def ruling(self, adopt=7, affected=None):
        return [call("request_revision", source="brief", source_version=1, target="Topology",
                     affected=affected or ["l", "r"], reason="结合通行权限重新组织",
                     arbitration={"review_id": 9, "adopt_id": adopt})]

    def test_lead_choice_stays_open_until_a_matching_new_topology_is_published(self):
        adopted = organization()
        adopted["links"][0]["kind"] = "controlled_door"
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(10, *self.dispute(), self.ruling())
        journal = Journal(self.path)
        pending = journal.usage("job")["coordination"]
        self.assertEqual(pending["lead_review"], [9])
        self.assertFalse(pending["messages"][-1]["ruling"]["implemented"])
        self.run_round(None, [self.delegate("Topology")],
                       [call("predict_access", brief_version=1, spaces=semantics())],
                       [call("publish_topology", **adopted)], *self.solve_first(), [])
        self.assertNotIn("select_candidate", self.inputs[10][2])
        self.assertIn("select_candidate", self.inputs[-1][2])
        final = journal.usage("job")["coordination"]
        self.assertEqual(final["lead_review"], [])
        self.assertEqual(final["messages"][-1]["ruling"],
                         dict(step=10, adopt_id=7, option="controlled_door", implemented=True))

    def test_lead_cannot_use_an_unrelated_message_to_override_the_dispute(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(10, *self.dispute(), self.ruling(adopt=3))
        status = Journal(self.path).usage("job")
        self.assertEqual(status["revision"], 3)
        self.assertEqual(status["steps"][-1]["reason"], "invalid_arguments")
        self.assertEqual(status["coordination"]["lead_review"], [9])

    def test_disputed_rooms_cannot_be_substituted_at_commit(self):
        with self.assertRaisesRegex(Denied, "invalid_arbitration"):
            self.run_round(None, *self.dispute(), self.ruling(affected=["l", "absent"]))
        journal = Journal(self.path)
        self.assertEqual(journal.usage("job")["coordination"]["lead_review"], [9])
        self.assertNotIn("revision", journal.read_terminal("job")["versions"])

    def test_agreed_counter_cannot_be_silently_replaced_by_the_original_idea(self):
        self.run_round(None, *self.start(), self.reply("Layout"),
                       self.message("Topology", "counter", 5, option="controlled_door", basis="access"),
                       self.reply("Topology"), self.message("Layout", "agree", 7),
                       [self.delegate("Topology")], [call("predict_access", brief_version=1, spaces=semantics())],
                       [call("publish_topology", **organization())], *self.solve_first(), [])
        self.assertIn("inspect_candidate", self.inputs[-1][2])
        self.assertNotIn("select_candidate", self.inputs[-1][2])
        self.assertEqual(Journal(self.path).usage("job")["coordination"]["awaiting_implementation"], [9])

    def test_area_conflict_can_reach_lead_and_analyst_without_a_layout(self):
        program = capacity(2)
        program["rooms"][0].update(min_area=3000, max_area=3200)
        self.run_round(None, [self.delegate()], [call("audit_program", **program)],
                       [call("publish_brief", **trip("l", "r"))], [self.delegate("Topology")],
                       [call("predict_access", brief_version=1, method="Frequency", spaces=semantics())],
                       [call("publish_topology", **organization())],
                       [call("discuss", to="Analyst", kind="feedback", project_version=1,
                             topic="floor_scope", basis="area")],
                       self.reply("Analyst"),
                       [call("discuss", to="Topology", kind="escalate", project_version=1,
                             topic="floor_scope", basis="area", reply_to=7)],
                       [call("request_revision", target="Analyst", source="brief", source_version=1,
                             affected=["l", "r"], reason="重新核对本层面积依据")], [])
        self.assertEqual(self.inputs[6][1]["receipts"][0]["issues"], ["minimum_exceeds_buildable"])
        for index, role in ((7, "Lead"), (8, "Analyst")):
            self.assertEqual(self.inputs[index][0], role)
            message, = self.inputs[index][1]["discussion"]
            self.assertEqual((message["topic"], message["basis"]), ("floor_scope", "area"))
            self.assertNotIn("difference", message)
        last = self.inputs[-1][1]
        self.assertEqual(last["data"]["revision"]["target"], "Analyst")
        self.assertEqual(last["versions"]["topology"], 0)
        self.assertEqual(last["versions"]["layout"], 0)
        self.assertEqual(last["versions"]["brief"], 1)

    def test_two_legacy_layout_conflicts_still_allow_two_formal_revisions(self):
        first = organization()
        first["links"][0].update(kind="window", actors=[])
        first["reviews"][0].update(decision="reject", reason="传递窗")
        second = organization()
        second["links"].append(second["links"][0] | {"kind": "indirect", "reason": "另有间接通路"})
        # Replay only the two legacy documents in this isolated journal. Require the
        # current gate to reject both, and use it normally for the corrected version.
        role = self.roles["Topology"]
        publish = next(tool for tool in role.tools if tool.name == "publish_topology")

        def replay(args, work):
            result = publish.run(args, work)
            if args not in (first, second):
                return result
            self.assertEqual(result.error, "invalid_organization")
            self.assertFalse(result.publish)
            expected = "journey_no_door_path" if args == first else "indirect_no_path"
            self.assertEqual(result.output["precheck"]["conflict"]["code"], expected)
            legacy = legacy_topology(args, work.data, work.versions)
            return Result(dict(links=len(args["links"]), reviewed=1, unreviewed=0), publish={"topology": legacy})

        self.roles["Topology"] = replace(role, tools=tuple(
            replace(t, run=replay) if t is publish else t for t in role.tools))

        def solve(v):
            return [call("solve_layout", brief_version=1, topology_version=v, rationale="复核患者行程")]
        def repair(v):
            return [call("request_revision", target="Topology", source="layout", source_version=v,
                         affected=["l", "r"], reason="按已核冲突修订")]
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(18, *self.start()[:4],
                           [call("predict_access", brief_version=1, spaces=semantics())],
                           [call("publish_topology", **first)], [self.delegate("Layout")], solve(1),
                           repair(1), [self.delegate("Topology")], [call("publish_topology", **second)],
                           [self.delegate("Layout")], solve(2), repair(2), [self.delegate("Topology")],
                           [call("publish_topology", **organization())], [self.delegate("Layout")], solve(3))
        self.assertEqual(self.inputs[8][1]["data"]["layout"]["conflicts"][0]["code"], "journey_no_door_path")
        self.assertEqual(self.inputs[13][1]["data"]["layout"]["conflicts"][0]["code"], "indirect_no_path")
        self.assertNotIn("layout", self.inputs[16][1]["data"])
        self.assertEqual(self.inputs[17][1]["versions"]["topology"], 3)
        status = Journal(self.path).usage("job")
        self.assertEqual(status["monitor"]["last_progress"]["documents"], ["layout"])
        self.assertEqual(status["monitor"]["interruptions"], [])
        journal = Journal(self.path)
        session = journal.begin("job", "view", "resume", self.revision, {"project": self.project}, None,
                                permissions=self.grant)
        try:
            candidate = session.snapshot(("layout",), ()).data["layout"]["summary"]["candidates"][0]
        finally:
            session.close()
        choice = dict(layout_version=3, candidate_id=candidate["candidate_id"])
        self.run_round(None, [call("inspect_candidate", **choice)],
                       [call("select_candidate", **choice, pending=candidate["pending"], reason="复核两次退修")])
        record = journal.read_selection(journal.read_terminal("job")["receipt_id"], None)
        self.assertEqual((record["versions"]["layout"], record["versions"]["revision"]), (3, 2))
        self.assertEqual(record["versions"]["brief"], 1)
        self.assertFalse(record["selection"]["completed"])
