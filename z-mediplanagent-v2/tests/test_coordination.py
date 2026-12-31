"""Recorded events only, no design ability claims."""
import json
import unittest
from graph.context import messages
from graph.state import initial, ROLES
from graph.workflow import route, transfer, role_node
from agents.layout.tools import TOOLS
from langchain_core.messages import AIMessage


class Coordination(unittest.TestCase):
    def setUp(self):
        self.s = initial("保留通行条件", {"entrances": [], "boundary": "边界资料"}, [], "design")
        self.s.update(turn=1, role="layout", versions={"brief": 1, "topology": 1},
                      brief={"rooms": []}, topology={"links": []})

    def handoff(self, **data):
        command = route(self.s, "transfer", transfer(**data), ROLES)
        self.s.update(command.update)
        self.s["turn"] += 1

    def test_failed_attempt_reaches_peer_and_comes_back_as_history_only(self):
        self.s["events"] = [dict(turn=1, role="layout", action="solve", published=[],
                                 note="unknown · attempt_limit R07 R20", versions=self.s["versions"])]
        self.s["turn"] = 2
        self.handoff(target="topology", reason="重评")
        self.assertIn("attempt_limit", messages(self.s)[1]["content"])
        self.s.update(versions={"brief": 1, "topology": 2})
        self.handoff(target="layout", reason="重新试排")
        view = json.loads(messages(self.s)[1]["content"])
        self.assertIn("R07", str(view["布局反馈"]))
        self.assertFalse(view["布局反馈"][0]["现行"])
        self.assertEqual(view["有效版本"]["topology"], 2)

    def test_only_owner_answers_then_another_role_verifies(self):
        self.handoff(target="topology", reason="复核", issue="核查通行关系")
        self.s.update(role="analyst")
        with self.assertRaisesRegex(ValueError, "责任"):
            self.handoff(target="layout", reason="越权", resolved=["Q1"])
        self.s.update(role="topology")
        self.handoff(target="layout", reason="依据任务书保留原通行关系", resolved=["Q1"])
        self.assertEqual(self.s["awaiting"][0]["id"], "Q1")
        self.assertIn("依据任务书", messages(self.s)[1]["content"])
        self.s.update(role="topology")
        with self.assertRaisesRegex(ValueError, "复核"):
            self.handoff(target="lead", reason="自行关闭", checks={"Q1": "自行复核"})
        self.s.update(role="layout")
        with self.assertRaisesRegex(ValueError, "证据"):
            self.handoff(target="lead", reason="仅有结论", checks={"Q1": " "})
        self.handoff(target="lead", reason="已复核", checks={"Q1": "逐项核对现行房表和拓扑，通行未变"})
        self.assertFalse(self.s["awaiting"])
        self.assertIn("Q1", self.s["events"][-1]["checks"])

    def test_duplicate_not_reissued_and_analyst_sees_site(self):
        self.handoff(target="analyst", reason="面积口径", issue="核对室内范围")
        self.assertIn("边界资料", messages(self.s)[1]["content"])
        with self.assertRaisesRegex(ValueError, "重复"):
            self.handoff(target="lead", reason="转述", issue="核对室内范围")

    def test_distinct_exhausted_searches_leave_choice_of_peer(self):
        self.s.update(turn=3, events=[dict(turn=i, role="layout", action="solve", published=[],
            note=f"unknown · attempt_limit R{i}", versions=self.s["versions"]) for i in (1, 2, 3)])
        sent = []
        class Probe:
            def invoke(self, **kw):
                sent.append(kw)
                return AIMessage("", tool_calls=[dict(name="transfer", id="x",
                    args=dict(target="lead", reason="评估试排证据"))])
        action = role_node(Probe(), "layout", ROLES, TOOLS)
        self.assertEqual(action(self.s, {"configurable": {"thread_id": "unit"}}).goto, "lead")
        self.assertNotIn("solve", [t["function"]["name"] for t in sent[0]["tools"]])

    def test_reviewer_can_return_same_id_for_further_work(self):
        self.handoff(target="topology", reason="核查门", issue="核对开口")
        self.handoff(target="layout", reason="改成传递窗", resolved=["Q1"])
        self.handoff(target="topology", reason="人员仍需通行", reopen=["Q1"])
        self.assertEqual([q["id"] for q in self.s["issues"]], ["Q1"])
        self.assertFalse(self.s["awaiting"])

    def test_published_tool_arguments_are_not_sent_twice(self):
        self.s.update(role="analyst", brief={"rooms": [{"id": "ONLY_CURRENT"}]})
        self.s["history"] = {"analyst": [[
            {"role": "assistant", "tool_calls": [{"function": {"name": "publish_brief"}}]},
            {"role": "tool", "content": "房表已提交。ONLY_CURRENT"}]]}
        self.s["events"] = [dict(turn=1, role="analyst", action="publish_brief",
                                 note="房表已提交。", published=["brief"])]
        self.assertEqual(str(messages(self.s)).count("ONLY_CURRENT"), 1)

    def test_repeated_peer_but_different_intent(self):
        from graph.state import identity
        def key(**fields):
            return identity(self.s, "transfer", dict(target="topology", **fields))
        self.assertNotEqual(key(issue="核对通路"), key(reopen=["Q1"]))
        self.assertNotEqual(key(reopen=["Q1"]), key(checks={"Q1": "实物通过"}))
        self.assertEqual(key(reason="交接"), key(reason="重复交接"))

    def test_superseded_reply_and_empty_conclusions_do_not_pass(self):
        self.handoff(target="topology", reason="复核", issue="核查通行关系")
        self.handoff(target="layout", reason="查门表", resolved=["Q1"])
        with self.assertRaisesRegex(ValueError, "证据"):
            self.handoff(target="lead", reason="口头结论", checks={"Q1": "OK"})
        self.s.update(versions={"brief": 2, "topology": 1}, topology=None)
        with self.assertRaisesRegex(ValueError, "失效|换版"):
            self.handoff(target="lead", reason="未再试", checks={"Q1": "原拓扑中门的通行关系已核对"})

    def test_count_only_current_search_receipts_once(self):
        self.s.update(turn=8, versions={"brief": 2, "topology": 2}, events=[
            dict(turn=i, role="layout", action="solve", note="unknown · attempt_limit",
                 versions={"brief": v, "topology": v}) for i, v in [(1, 1), (2, 1), (6, 2), (7, 2)]])
        self.handoff(target="topology", reason="有四次试排记录")
        view = json.loads(messages(self.s)[1]["content"])
        self.assertEqual(view["团队进展"]["layout"]["本版搜索耗尽轮次"], [6, 7])
        self.assertEqual([r["现行"] for r in view["布局反馈"]], [False, False, True, True])

    def test_incomplete_response_consumes_its_turn_but_unknown_delivery_stays_blocked(self):
        from infrastructure.data import Denied
        from unittest.mock import Mock
        model = Mock()
        act = role_node(model, "layout", ROLES, TOOLS)
        config = {"configurable": {"thread_id": "unit"}}
        for code in ["delivery_unknown", "turn_conflict", "provider_http_403"]:
            model.invoke.side_effect = Denied(code)
            with self.assertRaisesRegex(Denied, code):
                act(self.s, config)
        model.invoke.side_effect = Denied("incomplete_response")
        event = act(self.s, config)
        self.assertEqual(event.goto, "layout")
        self.assertEqual(event.update["turn"], 2)
        self.assertEqual(event.update["events"][-1]["action"], "invalid")
        self.assertNotIn("versions", event.update)
        self.s.update(event.update)
        self.assertIn("不完整", messages(self.s)[1]["content"])
        repeated = act(self.s, config)
        self.assertEqual(repeated.goto, "hold")
        self.assertEqual(repeated.update["turn"], 3)
