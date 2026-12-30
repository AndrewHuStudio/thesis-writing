"""Specialists exchange bounded, versioned messages under Lead delegations."""
from dataclasses import replace

from core.authority import _permissions
from core.data import Denied
from core.dialogue import blocks_selection
from core.store import Journal
from test_core_resume import ProtocolCase, call
from test_core_outbound import specimen
from test_core_feedback import capacity, trip
from test_tools_medigraph import semantics


class Dialogue(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.project = specimen()
        self.goal = self.project["commission"]
        self.scope = dict(disclosure="role_context_and_tools", parallel=False, tools={
            "Lead": ["delegate"], "Analyst": ["read_commission", "discuss"],
            "Topology": ["read_commission", "discuss"], "Layout": ["read_commission"]})
        self.question = dict(to="Topology", kind="clarify", topic="journey", project_version=1)
        self.reply = dict(to="Analyst", kind="propose", topic="journey", project_version=1, reply_to=2)

    def test_direct_delivery_reply_and_acknowledgement_across_two_pauses(self):
        self.grant = _permissions(self.scope, self.catalog)
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(2, [self.delegate()], [call("discuss", **self.question)])
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(2, [self.delegate("Topology")], [call("discuss", **self.reply)])
        ack = self.question | {"kind": "agree", "reply_to": 4}
        self.run_round(6, [self.delegate()], [call("discuss", **ack)], [self.delegate("Layout")], [], [])
        roles = [r for r, _, _ in self.inputs]
        self.assertEqual(roles, ["Lead", "Analyst", "Lead", "Topology", "Lead", "Analyst",
                                 "Lead", "Layout", "Lead"])
        question, = self.inputs[3][1]["discussion"]
        self.assertEqual((question["sender"], question["to"], question["id"]), ("Analyst", "Topology", 2))
        self.assertEqual(self.inputs[5][1]["discussion"][-1]["reply_to"], 2)
        self.assertEqual(self.inputs[6][1]["discussion"][-1]["kind"], "agree")
        self.assertNotIn("discussion", self.inputs[7][1])
        self.assertNotIn("delegate", self.inputs[3][2])
        self.assertEqual(Journal(self.path).usage("job")["attempts"], 9)
        self.assertEqual(self.revision, 1)

    def test_grant_requires_two_specialists_and_excludes_lead_and_parallel(self):
        tools = self.scope["tools"]
        for changes in (dict(parallel=True), dict(tools=tools | {"Lead": ["delegate", "discuss"]}),
                        dict(tools=tools | {"Topology": ["read_commission"]})):
            with self.subTest(change=changes), self.assertRaises(Denied):
                _permissions(self.scope | changes, self.catalog)

    def test_cannot_send_to_unapproved_role_or_delegate(self):
        self.grant = _permissions(self.scope, self.catalog)
        with self.assertRaises(Denied):
            self.run_round(4, [self.delegate()], [call("discuss", **(self.question | {"to": "Layout"}))])
        self.assertEqual(len(self.inputs), 2)
        self.assertEqual(Journal(self.path).usage("job")["state"], "sealed")

    def test_stale_project_refused(self):
        self.grant = _permissions(self.scope, self.catalog)
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.run_round(4, [self.delegate()],
                           [call("discuss", **(self.question | {"project_version": 2}))])

    def test_changed_scope_does_not_inherit_conversations(self):
        self.grant = _permissions(self.scope, self.catalog)
        self.run_round(4, [self.delegate()], [call("discuss", **self.question)], [])
        self.grant = replace(self.grant, tools={"Lead": ("delegate",), "Topology": ("read_commission",)})
        self.run_round(4, [self.delegate("Topology")], [], [])
        self.assertNotIn("discussion", self.inputs[4][1])
        self.assertNotIn("discuss", self.inputs[4][2])

    def test_unrelated_answer_and_unknown_thread_are_rejected(self):
        self.grant = _permissions(self.scope, self.catalog)
        with self.assertRaisesRegex(Denied, "invalid_discussion"):
            self.run_round(5, [self.delegate()], [call("discuss", **self.question)],
                           [self.delegate("Topology")], [call("discuss", **(self.reply | {"reply_to": 3}))])
        self.assertEqual(Journal(self.path).usage("job")["attempts"], 4)

    def test_unanswered_room_question_survives_a_prediction_for_the_same_brief(self):
        tools = dict(Lead=["delegate"], Analyst=["audit_program", "publish_brief"],
                     Topology=["read_commission", "discuss", "predict_access"],
                     Layout=["read_commission", "discuss"])
        self.grant = _permissions(self.scope | {"tools": tools}, self.catalog)
        question = dict(to="Topology", kind="propose", topic="door", project_version=1,
                        brief_version=1, room_indices=[0, 1])
        self.run_round(10, [self.delegate()], [call("audit_program", **capacity(2))],
                       [call("publish_brief", **trip("l", "r"))], [self.delegate("Layout")],
                       [call("discuss", **question)], [self.delegate("Topology")],
                       [call("predict_access", brief_version=1, method="Frequency", spaces=semantics())], [], [])
        before, after = self.inputs[6][1], self.inputs[7][1]
        self.assertEqual(before["discussion"][0]["room_indices"], [0, 1])
        self.assertEqual(after["discussion"], before["discussion"])
        self.assertEqual(self.inputs[8][1]["discussion"], before["discussion"])
        self.assertIn("predictions", after["data"])

    def test_approval_needs_a_reply_and_a_recipient_cannot_delegate(self):
        self.grant = _permissions(self.scope | {"tools": self.scope["tools"] | {
            "Lead": ["delegate", "select_candidate", "report_blocked"]}}, self.catalog)
        self.run_round(6, [self.delegate()], [call("discuss", **self.question)],
                       [self.delegate("Topology")], [call("discuss", **(self.reply | {"kind": "agree"}))], [])
        self.assertNotIn("select_candidate", self.inputs[2][2])
        self.assertIn("report_blocked", self.inputs[2][2])
        self.assertNotIn("delegate", self.inputs[3][2])
        self.assertFalse(blocks_selection(self.inputs[4][1]["discussion"]))
        self.assertNotIn("select_candidate", self.inputs[4][2])  # Still no candidate.
        self.assertEqual(self.inputs[4][1]["discussion"][-1]["kind"], "agree")

    def test_autonomous_duplicate_thread_pauses_without_losing_the_first_question(self):
        self.grant = _permissions(self.scope | {"autonomous": True}, self.catalog)
        reverse = dict(to="Analyst", kind="clarify", topic="journey", project_version=1)
        with self.assertRaisesRegex(Denied, "repeated_discussion"):
            self.run_round(None, [self.delegate()], [call("discuss", **self.question)],
                           [self.delegate("Topology")], [call("discuss", **reverse)],
                           usage={"total_tokens": 125})
        status = Journal(self.path).usage("job")
        self.assertEqual((status["state"], status["pause"], status["attempts"]), ("paused", "repeated_discussion", 4))
        self.assertEqual(status["coordination"]["pending"], [2])
        self.assertEqual(status["monitor"]["roles"]["Lead"]["total_tokens"], 250)
        self.assertEqual(status["monitor"]["roles"]["Analyst"]["last_progress"]["sequence"], 2)
        self.assertIsNone(status["monitor"]["roles"]["Topology"]["last_progress"])
        self.run_round(None, [call("discuss", **(self.reply | {"kind": "agree"}))], [])
        self.assertEqual(self.inputs[4][1]["task"], self.inputs[3][1]["task"])
        status = Journal(self.path).usage("job")
        self.assertEqual(status["coordination"]["pending"], [])
        self.assertEqual(status["coordination"]["decisions"], [5])
        self.assertEqual(status["monitor"]["roles"]["Topology"]["last_progress"]["sequence"], 5)
        self.assertEqual(status["attempts"], 6)

    def test_lead_may_issue_a_reply_only_assignment_when_an_inbox_is_pending(self):
        self.grant = _permissions(self.scope | {"autonomous": True}, self.catalog)
        reply_goal = "核对发给 Topology 的待答专业消息并直接答复"
        respond = call("delegate", role="Topology", goal=reply_goal)
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(3, [self.delegate()], [call("discuss", **self.question)], [respond])
        self.run_round(None, [call("discuss", **(self.reply | {"kind": "agree"}))], [])
        _, context, tools = self.inputs[3]
        self.assertEqual((context["goal"], tools), (reply_goal, ["discuss"]))
        self.assertEqual(context["discussion"][0]["id"], 2)
        self.assertNotIn("select_candidate", tools)
        self.assertEqual(Journal(self.path).usage("job")["coordination"]["decisions"], [4])

    def test_unrequested_reply_assignment_is_not_a_standing_grant(self):
        self.grant = _permissions(self.scope, self.catalog)
        with self.assertRaisesRegex(Denied, "invalid_arguments"):
            self.run_round(4, [call("delegate", role="Topology", goal="核对发给 Topology 的待答专业消息并直接答复")])
        self.assertEqual(len(self.inputs), 1)

    def test_escalation_retains_lead_review_and_blocks_a_direct_selection_commit(self):
        self.grant = _permissions(self.scope | {"tools": self.scope["tools"] | {
            "Lead": ["delegate", "select_candidate", "report_blocked"]}}, self.catalog)
        self.run_round(8, [self.delegate()], [call("discuss", **self.question)], [self.delegate("Topology")],
                       [call("discuss", **(self.reply | {"kind": "escalate"}))], [])
        self.assertNotIn("select_candidate", self.inputs[-1][2])
        self.assertIn("report_blocked", self.inputs[-1][2])
        db = Journal(self.path)
        self.assertEqual(db.usage("job")["coordination"]["lead_review"], [4])
        session = db.begin("job", "final", "resume", self.revision, {"project": self.project}, 1,
                           permissions=self.grant)
        self.addCleanup(session.close)
        with self.assertRaisesRegex(Denied, "discussion_pending"):
            session.publish(session.snapshot((), ("selection",)),
                            {"selection": {"status": "selected", "completed": False}}, terminal="selected")
        self.assertNotIn("terminal", session.status())

    def test_stale_brief_invalidates_the_indexed_question_without_erasing_the_receipt(self):
        tools = dict(Lead=["delegate"], Analyst=["audit_program", "publish_brief"],
                     Topology=["read_commission", "discuss"], Layout=["read_commission", "discuss"])
        self.grant = _permissions(self.scope | {"tools": tools}, self.catalog)
        question = dict(to="Topology", kind="propose", topic="door", project_version=1,
                        brief_version=1, room_indices=[0, 1])
        self.run_round(9, [self.delegate()], [call("audit_program", **capacity(2))],
                       [call("publish_brief", **trip("l", "r"))], [self.delegate("Layout")],
                       [call("discuss", **question)], [])
        journal = Journal(self.path)
        self.assertEqual(journal.usage("job")["coordination"]["pending"], [5])
        session = journal.begin("job", "change", "resume", self.revision, {"project": self.project}, 1,
                                permissions=self.grant)
        self.addCleanup(session.close)
        view = session.snapshot(("project",), ("draft",))
        session.publish(view, {"draft": {"changed": True}})
        self.assertEqual(session.discussion("Topology", "future", self.grant), [])
        self.assertEqual(journal.usage("job")["coordination"]["pending"], [])
        session.publish(session.snapshot((), ()), {}, terminal="blocked")
        self.assertEqual(journal.read_terminal("job")["steps"][4]["discussion"]["room_indices"], [0, 1])

    def test_reply_never_replaces_formal_work_or_a_new_lead_delegation(self):
        self.grant = _permissions(self.scope | {"autonomous": True}, self.catalog)
        reply = call("delegate", role="Topology", goal="核对发给 Topology 的待答专业消息并直接答复")
        self.run_round(None, [self.delegate()], [call("discuss", **self.question)], [reply],
                       [call("discuss", **(self.reply | {"kind": "agree"}))],
                       [self.delegate("Topology")], [call("read_commission")], [], [])
        self.assertEqual(self.inputs[3][2], ["discuss"])
        self.assertIn("read_commission", self.inputs[5][2])
        self.assertNotEqual(self.inputs[5][1]["task"], self.inputs[3][1]["task"])
        self.assertEqual(self.inputs[4][1]["receipts"][0]["published"], {})
        self.assertEqual(self.revision, 1)
        report = Journal(self.path).usage("job")
        self.assertEqual(report["monitor"]["interruptions"], [])
        self.assertEqual(report["monitor"]["roles"]["Topology"]["attempts"], 3)
