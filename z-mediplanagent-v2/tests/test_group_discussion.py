"""Brief-scoped professional questions. No external services or project journals."""
from dataclasses import replace

from core.authority import design_review
from core.budget import PauseRequested
from core.data import Denied
from core.dialogue import REPLY_GOALS, arbitration_options, blocks_selection, schema
from core.store import Journal
from core.validation import InvalidArguments, validate_call
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_core_resume import ProtocolCase, call


class GroupDiscussion(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.project = specimen()
        self.goal = self.project["commission"]
        self.grant = replace(design_review(self.catalog)[1], autonomous=True)
        self.program = capacity(2)
        room, waiting = self.program["rooms"]
        self.program["rooms"].extend([dict(room, id="s"), dict(waiting, id="w")])
        self.question = dict(to="Layout", kind="clarify", topic="waiting_service", basis="service",
                             project_version=1, brief_version=1, room_indices=[1, 0, 2])

    def start(self, **changes):
        return [[self.delegate()], [call("audit_program", **self.program)],
                [call("publish_brief", **trip("l", "r"))], [self.delegate("Topology")],
                [call("discuss", **(self.question | changes))]]

    def reply(self, **changes):
        args = dict(self.question, to="Topology", kind="agree", reply_to=5)
        return [[call("delegate", role="Layout", goal=REPLY_GOALS["Layout"])],
                [call("discuss", **(args | changes))]]

    def test_waiting_set_delivered_after_pause_without_publishing_relationships(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(5, *self.start())
        journal = Journal(self.path)
        self.assertEqual(journal.usage("job")["coordination"]["pending"], [5])
        self.run_round(None, *self.reply(room_indices=[2, 1, 0]), [])
        role, context, tools = self.inputs[6]
        self.assertEqual((role, tools), ("Layout", ["discuss"]))
        original, = context["discussion"]
        ids = [context["data"]["brief"]["rooms"][i]["id"] for i in original["room_indices"]]
        self.assertEqual(set(ids), {"r", "s", "l"})
        self.assertTrue(blocks_selection([original]))
        messages = self.inputs[7][1]["discussion"]
        self.assertFalse(blocks_selection(messages))
        self.assertEqual(messages[-1]["reply_to"], 5)
        self.assertNotIn("implemented", messages[-1])
        self.assertEqual(self.inputs[7][1]["versions"]["topology"], 0)
        self.assertEqual(journal.usage("job")["coordination"]["pending"], [])

    def test_group_and_building_are_not_pair_options_or_grants_to_analyst(self):
        params = schema("Topology", self.grant.tools)
        for topic in ("room_set", "functional_group", "waiting_service", "public_circulation"):
            validate_call(params, self.question | dict(topic=topic))
        invalid = [dict(topic="door"), dict(topic="building"), dict(to="Analyst"),
                   dict(room_indices=[1]), dict(room_indices=[1, 1, 2]),
                   dict(kind="propose", option="door"), dict(kind="counter", option="wall", reply_to=3),
                   dict(kind="feedback", note="private")]
        for fields in invalid:
            with self.subTest(fields=fields), self.assertRaises(InvalidArguments):
                validate_call(params, self.question | fields)
        with self.assertRaises(InvalidArguments):
            validate_call(schema("Analyst", self.grant.tools), self.question)
        for key in ("basis", "room_indices", "brief_version"):
            with self.subTest(key=key), self.assertRaises(InvalidArguments):
                validate_call(params, {k: v for k, v in self.question.items() if k != key})

    def test_building_escalation_needs_lead_and_cannot_invent_a_pair_ruling(self):
        self.question.update(topic="building", kind="feedback", basis="site")
        del self.question["room_indices"]
        self.run_round(None, *self.start(), *self.reply(kind="escalate"), [])
        state = Journal(self.path).usage("job")["coordination"]
        self.assertEqual(state["lead_review"], [7])
        self.assertTrue(blocks_selection(state["messages"]))
        self.assertFalse(arbitration_options(state["messages"]))
        self.assertNotIn("room_indices", state["messages"][0])

    def test_reordered_traffic_members_do_not_reopen_the_same_issue(self):
        # A fresh inquiry must use an authorized consultation, not an unavailable solve.
        tools = self.grant.tools
        self.grant = replace(self.grant, tools=tools | {"Layout": (*tools["Layout"], "read_commission")})
        self.question.update(topic="public_circulation", basis="journey")
        repeat = self.question | dict(to="Topology", room_indices=[0, 2, 1])
        with self.assertRaisesRegex(PauseRequested, "repeated_discussion"):
            self.run_round(None, *self.start(), [self.delegate("Layout")], [call("discuss", **repeat)])
        self.assertEqual(Journal(self.path).usage("job")["coordination"]["pending"], [5])

    def test_members_must_be_known_and_cannot_change_on_reply(self):
        with self.assertRaisesRegex(Denied, "invalid_discussion"):
            self.run_round(None, *self.start(), *self.reply(room_indices=[1, 0, 3]))

    def test_reject_member_outside_current_schedule(self):
        with self.assertRaisesRegex(Denied, "invalid_discussion"):
            self.run_round(None, *self.start(room_indices=[1, 2, 4]))

    def test_reissued_draft_removes_open_group_but_preserves_original_step(self):
        room = self.program["rooms"][0] | {"min_area": 15}
        self.run_round(None, *self.start(topic="functional_group"), [self.delegate()],
                       [call("audit_program", project_version=1, draft_version=1,
                             replace_ids=["r"], rooms=[room])], [],
                       [call("report_blocked", reason="任务书待重新核定")])
        self.assertNotIn("discussion", self.inputs[6][1])
        self.assertNotIn("discussion", self.inputs[-1][1])
        self.assertNotIn("brief", self.inputs[-1][1]["data"])
        self.assertEqual(self.inputs[-1][1]["data"]["draft"]["rooms"][0]["min_area"], 15)
        journal = Journal(self.path)
        self.assertEqual(journal.usage("job")["coordination"]["pending"], [])
        self.assertEqual(journal.read_terminal("job")["steps"][4]["discussion"]["topic"], "functional_group")
