"""A partial search is evidence about a branch, not a candidate or impossibility proof."""
import json
import unittest

from agents.layout.layout_engine.search import search
from agents.layout.tools import _feedback
from graph.context import messages
from graph.state import initial
from services.geometry.inputs import read
from test_layout_engine_constraints import chain


class LayoutDiagnostics(unittest.TestCase):
    def trial(self, limit, decisions=()):
        stats = {}
        self.assertIsNone(search(read(**chain(8)), stats, attempt_limit=limit, decisions=decisions))
        self.assertEqual(stats["attempts"], limit)
        message, result = _feedback(dict(status="unknown", conflicts=[dict(code="attempt_limit")],
                                         measurements=stats))
        self.assertIsNone(result)
        self.assertIn("不等于无解", message)
        self.assertNotIn("bounds", message)
        return json.loads(message[message.index("{"):])

    def test_budget_stop_does_not_blame_last_rejected_room(self):
        detail = self.trial(3)
        self.assertEqual(detail["deepest_placed"], 2)
        self.assertEqual(detail["last_conflict"]["room"], "a")
        self.assertIn("frontier", detail)
        sample = detail["frontier"]
        self.assertEqual(sample["next_room"], "c")
        self.assertEqual(sample["rejected"], {})
        anchor, = sample["anchors"]
        self.assertEqual(anchor["anchor"], "b")
        self.assertEqual(anchor["min_mm"], 1302)
        room, side, mm = anchor["occupied"][0]
        self.assertEqual(room, "a")
        self.assertIn(side, ("x_min", "x_max", "y_min", "y_max"))
        self.assertGreaterEqual(mm, 1302)
        self.assertEqual(detail["unprobed"]["count"], 6)
        self.assertEqual(detail["unprobed"]["sample"], ["c", "d", "e", "f"])

    def test_rejected_position_is_a_probe_not_an_unvisited_room(self):
        detail = self.trial(2)
        self.assertIn("frontier", detail)
        self.assertEqual(detail["frontier"]["next_room"], "a")
        self.assertEqual(detail["frontier"]["rejected"], {"entrances": 1})
        self.assertEqual(detail["unprobed"]["count"], 6)
        self.assertNotIn("a", detail["unprobed"]["sample"])

    def test_same_side_with_no_new_position_still_probed_dimensions(self):
        detail = self.trial(5, decisions=(("b", "a", 0), ("b", "c", 0)))
        sample = detail["frontier"]
        self.assertEqual(sample["next_room"], "c")
        self.assertEqual(sample["anchors"][0]["occupied"][0][:2], ["a", "x_max"])
        self.assertEqual(sample["rejected"], {"empty_domain": 3})
        self.assertEqual(detail["unprobed"]["count"], 5)
        self.assertNotIn("c", detail["unprobed"]["sample"])

    def test_handoff_distinguishes_suggested_approaches_from_fixed_door_positions(self):
        args = chain(8)
        suggested, other = args["site"]["entrances"]
        suggested["role"] = "suggested"
        other["role"] = "exit"
        state = initial("需保留对外接驳", args["site"], [], "design")
        versions = {"brief": 1, "topology": 1}
        state.update(brief=args["brief"], topology=args["topology"], versions=versions, turn=1)
        state["events"] = [dict(turn=1, role="layout", action="solve", versions=versions,
                                note="unknown · 试排 " + json.dumps(self.trial(3)))]
        for role in ("layout", "topology", "lead"):
            view = json.loads(messages(state | {"role": role})[1]["content"])
            hint = view["协作提示"]["接驳复核"]
            self.assertEqual(hint["建议点"], [suggested["id"]])
            self.assertIn("门位", hint["核对"])
            self.assertIn("共墙", hint["核对"])
            self.assertIn("occupied", view["布局反馈"][0]["结果"])
        state.update(versions={"brief": 1, "topology": 2})
        self.assertNotIn("接驳复核", messages(state)[1]["content"])

    def test_success_does_not_inherit_branch_diagnostics(self):
        stats = {}
        self.assertIsNotNone(search(read(**chain(8)), stats, attempt_limit=12))
        self.assertNotIn("frontier", stats)
        self.assertNotIn("unprobed", stats)

    def test_resumed_role_can_check_all_contacts_before_retrying_the_same_revision(self):
        from test_face_capacity import fan
        args = fan([3] * 9, side=2, area=11)
        state = initial("接面复核", args["site"], [], "design") | args
        state.update(versions=dict(brief=1, topology=1), turn=3, events=[
            dict(turn=2, role="layout", action="solve", versions=dict(brief=1, topology=1),
                 note='unknown · 试排 {"code":"attempt_limit"}')])
        for role in ("topology", "layout", "lead"):
            view = json.loads(messages(state | {"role": role})[1]["content"])
            diagnostic = view["协作提示"]["整组接面复核"]
            self.assertEqual(diagnostic["room"], "hub")
            self.assertEqual(len(diagnostic["neighbors"]), 9)
            self.assertIn("角", diagnostic["explanation"])
        state.update(role="topology", versions=dict(brief=1, topology=2))
        self.assertNotIn("整组接面复核", messages(state)[1]["content"])
