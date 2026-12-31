"""Coordination permissions and evidence, no design claims."""
import unittest

from graph.context import messages
from graph.state import initial, identity, ROLES
from graph.workflow import route, transfer


class Escalation(unittest.TestCase):
    def setUp(self):
        self.s = initial("委托", {}, [], "design")
        self.s.update(role="layout", versions={"brief": 1}, brief={"rooms": []}, turn=1)
        self.hand("topology", issue="核查服务联系", reason="联系与职责有争议")

    def hand(self, target, reason="请按原条件核查职责边界", **extra):
        cmd = route(self.s, "transfer", transfer(target=target, reason=reason, **extra), ROLES)
        self.s.update(cmd.update)
        self.s["turn"] += 1

    def test_issue_referred_ruled_answered_checked(self):
        self.hand("lead", refer=["Q1"])
        self.assertEqual(self.s["issues"][0]["target"], "lead")
        ruling = "保持委托服务范围，由需求专业核查服务房间。"
        self.hand("analyst", refer=["Q1"], rulings={"Q1": ruling})
        q, = self.s["issues"]
        self.assertEqual((q["id"], q["owner"], q["source"]), ("Q1", "analyst", "layout"))
        self.assertIn(ruling, messages(self.s)[1]["content"])
        self.hand("layout", resolved=["Q1"], reason="已逐项复核房表服务联系，与委托一致")
        self.assertFalse(self.s["issues"])
        self.assertEqual(self.s["awaiting"][0]["target"], "analyst")
        self.hand("lead", checks={"Q1": "核对房表第一版，服务归属与委托一致"})
        self.assertFalse(self.s["awaiting"])
        self.assertEqual(self.s["events"][2]["rulings"]["Q1"], ruling)
        self.assertEqual(self.s["events"][1]["refer"], ["Q1"])

    def test_no_silent_reassignment_or_false_approval(self):
        with self.assertRaisesRegex(ValueError, "Lead"):
            self.hand("analyst", rulings={"Q1": "我来宣布直接关闭，已经完成。"})
        self.s.update(role="analyst")
        with self.assertRaisesRegex(ValueError, "权限|责任"):
            self.hand("lead", refer=["Q1"])
        self.s.update(role="topology")
        with self.assertRaisesRegex(ValueError, "重复|同时"):
            self.hand("lead", refer=["Q1"], resolved=["Q1"])
        self.assertEqual(self.s["issues"][0]["target"], "topology")
        self.hand("layout", resolved=["Q1"], reason="核查服务房间，服务流程待复测")
        with self.assertRaisesRegex(ValueError, "证据"):
            self.hand("lead", checks={"Q1": "核查服务房间，服务流程待复测"})

    def test_lead_reply_is_reviewed_independently(self):
        self.hand("lead", refer=["Q1"])
        self.hand("layout", resolved=["Q1"], rulings={"Q1": "委托保留服务，当前答复范围只涉及权属。"})
        self.s["role"] = "lead"
        with self.assertRaisesRegex(ValueError, "复核"):
            self.hand("layout", checks={"Q1": "根据我的意见处理完毕"})
        self.s["role"] = "layout"
        self.hand("lead", reopen=["Q1"], reason="答复中仍无原表对应行，请补充")
        self.assertIn("原表对应行", self.s["issues"][0]["returned"])
        self.assertFalse(self.s["awaiting"])

    def test_forwarding_differs_from_routine_transfer(self):
        def key(**data):
            return identity(self.s, "transfer", dict(target="lead", **data))
        self.assertNotEqual(key(), key(refer=["Q1"]))
        self.assertNotEqual(key(refer=["Q1"]), key(refer=["Q2"]))
        self.assertEqual(key(refer=["Q1"]), key(refer=["Q1"], reason="换措辞"))

    def test_only_exact_failed_trial_duplicates_are_omitted(self):
        self.s.update(role="layout", versions={"brief": 1, "topology": 1}, topology={"links": []})
        note = 'unknown · attempt_limit {"deepest_placed": 7}'
        self.s["events"].extend(dict(turn=t, role="layout", action="solve", note=note, previous=[],
                                     versions=self.s["versions"]) for t in (2, 3))
        self.s["turn"] = 3
        group = [{"role": "assistant", "tool_calls": [{"function": {"name": "solve", "arguments": "{}"}}]},
                 {"role": "tool", "content": note, "name": "solve"}]
        self.s["history"] = {"layout": [group]}
        request = messages(self.s)
        self.assertIn("协作提示", request[1]["content"])
        self.assertIn("deepest_placed", request[1]["content"])
        self.assertFalse(any(m["role"] == "tool" for m in request))
        group[-1]["content"] += " 额外证据"
        self.assertIn("额外证据", str(messages(self.s)))

    def test_lead_who_previously_answered_cannot_review_after_referral(self):
        self.hand("lead", refer=["Q1"])
        self.hand("layout", resolved=["Q1"], reason="核查表格后保留全部功能")
        self.hand("lead", reopen=["Q1"])
        self.hand("analyst", refer=["Q1"])
        self.hand("lead", resolved=["Q1"], reason="另核对逐间清单后的结果")
        with self.assertRaisesRegex(ValueError, "复核"):
            self.hand("layout", checks={"Q1": "再次核对了原委托，条目齐全"})
        self.s["role"] = "layout"
        with self.assertRaisesRegex(ValueError, "证据"):
            self.hand("analyst", checks={"Q1": "另 核对逐间清单后的结果。"})
        self.hand("analyst", checks={"Q1": "逐行对照表内条目后确认约束无遗漏"})

    def test_unsupported_refer_not_offered_in_pair(self):
        from unittest.mock import Mock
        from langchain_core.messages import AIMessage
        from graph.workflow import role_node
        model = Mock()
        model.invoke.return_value = AIMessage("", tool_calls=[dict(name="pause", args={"reason": "暂停"}, id="p")])
        self.s.update(mode="brief", role="lead", issues=[dict(id="Q1", source="analyst", target="lead")])
        node = role_node(model, "lead", ("lead", "analyst"), [])
        node(self.s, {"configurable": {"thread_id": "unit"}})
        specs = {t["function"]["name"]: t["function"]["parameters"]["properties"]
                 for t in model.invoke.call_args.kwargs["tools"]}
        self.assertNotIn("refer", specs["transfer"])
        self.assertNotIn("finish", specs)
        self.assertIn("rulings", specs["transfer"])

    def test_malformed_directions_are_never_collapsed_to_free_search(self):
        from graph.coordination import solve_evidence
        from graph.context import _included
        group = [{"role": "assistant", "tool_calls": [{"function": {
            "name": "solve", "arguments": '{"placements":false}'}}]}, {"role": "tool", "name": "solve",
            "content": "工具执行失败，请核对参数与专业输入。"}]
        result = solve_evidence(group[1]["content"], group[0])
        self.assertNotEqual(result["previous"], [])
        self.assertFalse(_included(group, [{"结果": group[1]["content"], "接面": [], "现行": True}]))

    def test_compares_actual_link_changes_not_the_handoff_claim(self):
        from graph.coordination import link_changes
        def link(a, b, kind="door"):
            return dict(a=a, b=b, kind=kind, actors=["staff"])
        before = dict(links=[link("s", "a"), link("b", "a"), link("c", "d")])
        after = dict(links=[link("a", "s"), link("a", "b", "controlled_door"), link("e", "f")])
        result = link_changes(before, after)
        self.assertNotIn("s", str(result))
        self.assertEqual(result["新增"], [["e", "f", "door"]])
        self.assertEqual(result["撤销"], [["c", "d", "door"]])
        self.assertEqual(result["类型变化"], [["a", "b", "door", "controlled_door"]])
        self.s["events"].append(dict(action="publish_topology", turn=2, role="topology",
                                     versions={"topology": 2}, note="已改", link_changes=result))
        self.s.update(topology=after, versions={"brief": 1,"topology": 2})
        self.assertIn("类型变化", messages(self.s)[1]["content"])
        self.s["topology"] = None
        self.assertNotIn("类型变化", messages(self.s)[1]["content"])

    def test_stale_answers_only_offer_return_never_approval(self):
        from unittest.mock import Mock
        from langchain_core.messages import AIMessage
        from graph.workflow import role_node
        self.hand("layout", resolved=["Q1"], reason="对照首版房表核对完成")
        self.s.update(versions={"brief": 2})
        model = Mock()
        model.invoke.return_value = AIMessage("", tool_calls=[dict(name="pause", args={"reason": "核对"}, id="p")])
        role_node(model, "layout", ROLES, [])(self.s, {"configurable": {"thread_id": "unit"}})
        params = next(t["function"]["parameters"]["properties"] for t in model.invoke.call_args.kwargs["tools"]
                      if t["function"]["name"] == "transfer")
        self.assertNotIn("checks", params)
        self.assertEqual(params["reopen"]["items"]["enum"], ["Q1"])

    def test_reviewer_sees_who_can_refresh_a_stale_answer(self):
        import json
        self.hand("layout", resolved=["Q1"], reason="对照旧版房表核实")
        self.s.update(versions={"brief": 2})
        data = json.loads(messages(self.s)[1]["content"])
        self.assertEqual(data["协作提示"]["待按原号退回"], {"topology": ["Q1"]})
        self.assertEqual(data["协作提示"]["上轮交接已复核"], [])
        self.s.update(role="analyst")
        self.assertNotIn("待按原号退回", json.loads(messages(self.s)[1]["content"]).get("协作提示", {}))

    def test_cross_role_trial_statistics_not_cut_off_inside_json(self):
        import json
        note = "unknown · " + "回执" * 277 + json.dumps({"attempts": 1200, "failed_entries": [
            {"entry": "service", "room": "store", "count": 20}]})
        self.s["events"].append(dict(turn=2, role="layout", action="solve", note=note,
                                     versions=self.s["versions"], published=[]))
        self.hand("lead")
        trial = json.loads(messages(self.s)[1]["content"])["布局反馈"][0]["结果"]
        self.assertEqual(trial, note)
        self.assertEqual(json.loads(trial[trial.index("{"):])["failed_entries"][0]["count"], 20)

    def test_long_structured_receipt_keeps_parseable_evidence(self):
        import json
        from graph.coordination import _trial_note
        note = "unknown · " + json.dumps(dict(attempts=12, failed_entries=[{"entry": "e", "count": 10}],
                                                code="attempt_limit", extra="x" * 3000))
        short = _trial_note(note)
        self.assertLess(len(short), 1200)
        detail = json.loads(short[short.index("{"):])
        self.assertEqual(detail["attempts"], 12)
        self.assertEqual(detail["failed_entries"][0]["count"], 10)
        self.assertNotIn("extra", detail)

    def test_recovery_keeps_task_and_surfaces_review_debt_without_removing_tools(self):
        self.hand("layout", resolved=["Q1"], reason="已按第一版核对")
        self.s["versions"] = {"brief": 2}
        self.s["last_error"] = "响应不完整"
        self.s["events"].append(dict(role="layout", turn=3, action="invalid", note="未执行",
                                     failure="incomplete_response"))
        request = messages(self.s)
        self.assertIn(self.s["task"], request[1]["content"])
        self.assertIn("复核", request[-1]["content"])
        self.assertIn("Q1", request[-1]["content"])
        self.assertIn("响应不完整", request[-1]["content"])
