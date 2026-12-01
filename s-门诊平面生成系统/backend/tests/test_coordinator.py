import json
import unittest
from unittest.mock import patch

from orchestration.coordinator import coordinate, invoke_action
from domain.inputs import DesignError


RING = [[0, 0], [24, 0], [20, 12], [0, 12], [0, 0]]


class CoordinatorTests(unittest.TestCase):
    def test_failed_child_preserves_nested_draft(self):
        initial = {"floor": {"spaces": [{"count": 2}]}}

        def failing_edit(action, config, working, emit):
            working["floor"]["spaces"][0]["count"] = 4
            raise DesignError("无法核实数量")

        with patch("orchestration.coordinator.execute_action", side_effect=failing_edit), self.assertRaises(DesignError):
            invoke_action("revise", None, initial, lambda event: None)
        self.assertEqual(initial["floor"]["spaces"][0]["count"], 2)

    def run_turn(self, decisions, **state):
        events, contexts = [], []
        script = iter(decisions)

        def model(config, prompt, data, publish, *, reader):
            contexts.append(data)
            action, text = next(script)
            return reader(iter([action[:2], action[2:] + "\r\n", text]), publish)

        with patch("orchestration.coordinator.stream_chat", side_effect=model), patch(
            "agents.requirements.actions.research_scope", return_value=({}, [])
        ):
            result = coordinate(None, dict({"message": "测试请求", "boundary": RING}, **state), events.append)
        return result, contexts, events

    def test_measure_then_answer_uses_actual_tool_result(self):
        result, calls, events = self.run_turn([("measure", "我先核对各边长度。"), ("final", "最长边为 24 米。")])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(calls[1]["observations"][0]["result"]["longest_m"], 24)
        self.assertNotIn("measure", calls[1]["available"])
        order = [e.get("event", e["kind"]) for e in events]
        self.assertEqual(order, ["thinking", "speaking", "text_delta", "call", "returned",
                                 "thinking", "speaking", "text_delta"])
        self.assertFalse(next(e for e in events if e.get("event") == "call")["delegated"])

    def test_same_context_can_answer_or_request_input_without_delegation(self):
        for action, status in [("ask", "waiting"), ("final", "completed")]:
            result, _, events = self.run_turn([(action, "询问或答复")])
            self.assertEqual(result["status"], status)
            self.assertFalse(any(e.get("event") == "call" for e in events))

    def test_delegate_then_reinspect_before_answering(self):
        draft = {"rooms": [{"id": "R1", "name": "候诊区", "min_area_m2": 20, "max_area_m2": 30}]}
        with patch("agents.requirements.actions.draft_program", return_value=draft):
            result, contexts, events = self.run_turn([("propose", "先拟清单。"), ("inspect", "我再查清单。"),
                                                      ("final", "候诊区建议 20 至 30 平方米。")])
        self.assertEqual(contexts[-1]["observations"][-1]["result"]["spaces"][0]["min_area_m2"], 20)
        self.assertEqual([e["delegated"] for e in events if e.get("event") == "call"], [True, False])
        self.assertTrue(any(e.get("tools") == ["draft_program"] for e in events))
        self.assertEqual(result["status"], "completed")

    def test_attachment_is_read_locally_and_failures_return_to_supervisor(self):
        def fail(upload, allow, emit):
            self.assertEqual(upload["path"], "private-file.docx")
            emit(dict(kind="stage", stage="task", verified_findings=[{"title": "已核对"}]))
            raise DesignError("一条流线缺少原文")
        with patch("agents.requirements.actions.extract_upload", side_effect=fail):
            result, contexts, events = self.run_turn([("extract", "先核对原文。"), ("final", "有一条流线待核对。")],
                                                     upload={"path": "private-file.docx"})
        self.assertEqual(contexts[0]["available"], ["extract"])
        self.assertNotIn("private-file.docx", str(contexts))
        self.assertEqual(contexts[1]["available"], ["ask", "final"])
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any(e.get("event") == "failed" for e in events))

    def test_inactive_agents_and_unfinished_decisions_cannot_dispatch(self):
        with self.assertRaises(DesignError), patch("orchestration.coordinator.invoke_action") as tool, patch(
            "orchestration.coordinator.ask_json", return_value={"action": "generate", "message": "仍不开放"}
        ):
            self.run_turn([("generate", "运行拓扑")])
        tool.assert_not_called()

    def test_recovers_bad_header_without_scheduling_an_extra_job(self):
        with patch("orchestration.coordinator.ask_json", return_value={"action": "final", "message": "最长边为 24 米。"}):
            result, _, events = self.run_turn([("measure", "先核对边长。"), ("unknown", "格式异常")])
        self.assertEqual(result["message"], "最长边为 24 米。")
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["measure"])
        with self.assertRaises(DesignError), patch("orchestration.coordinator.invoke_action") as tool:
            self.run_turn([("propose", "")])
        tool.assert_not_called()

    def test_native_pick_supplies_measured_geometry_before_the_first_decision(self):
        history = [{"user": "我选好以后先分析场地。", "assistant": "请选定轮廓。"}]
        _, contexts, events = self.run_turn([("ask", "主要临路的是哪条边？")],
            message=None, selection_only=True, client_actions=True, history=history)
        self.assertEqual(contexts[0]["history"], history)
        self.assertIsNone(contexts[0]["message"])
        geometry = contexts[0]["selected_geometry"]
        self.assertEqual((geometry["area_m2"], geometry["longest_m"]), (264, 24))
        self.assertFalse(geometry["entrance_selected"])
        self.assertEqual(set(contexts[0]["available"]), {"final", "ask", "recommend_cases"})
        self.assertFalse(any(e.get("event") == "call" for e in events))

    def test_native_pick_can_follow_an_existing_case_request_without_a_brief(self):
        cases = {"options": [], "gaps": ["未找到可核对的案例"]}
        with patch("agents.requirements.actions.recommend_cases", return_value=cases) as search:
            _, contexts, events = self.run_turn([("recommend_cases", "查找相关案例。"), ("final", "暂缺依据。")],
                message=None, selection_only=True,
                history=[{"user": "先找类似案例。", "assistant": "请选定范围。"}])
        search.assert_called_once()
        self.assertEqual(contexts[-1]["observations"], [{"action": "recommend_cases", "result": cases}])
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["recommend_cases"])

    def test_boundary_event_in_history_is_not_a_past_user_request(self):
        history = [{"event": "boundary_selected", "assistant": "已了解边界。"},
                   {"user": "以普通门诊为主。", "assistant": "好的。"}]
        with patch("agents.requirements.actions.draft_program", return_value={"rooms":[]}) as draft:
            self.run_turn([("propose", "拟定清单。"), ("final", "草稿已生成。")], history=history)
        self.assertEqual(json.loads(draft.call_args.args[-1])["previous_user_requests"], ["以普通门诊为主。"])
        with self.assertRaises(DesignError):
            self.run_turn([], message=None, selection_only=True, boundary=None)

    def test_pick_can_consult_cases_without_replacing_existing_floor_choices(self):
        floor = {"project": {"location": "上海"}, "cases": {"selected": ["已有选择"]}}
        with patch("agents.requirements.actions.recommend_cases", return_value={"options": []}) as search:
            _, contexts, events = self.run_turn([("recommend_cases", "查找参考。"), ("final", "已查阅。")],
                message=None, selection_only=True, floor=floor)
        self.assertIn("inspect", contexts[0]["available"])
        search.assert_called_once()
        self.assertEqual(search.call_args.args, (floor["project"],))
        self.assertNotIn("draft", next(e for e in events if e.get("event") == "returned")["result"])
        self.assertEqual(floor["cases"]["selected"], ["已有选择"])

    def test_followups_are_drafts_separate_from_the_streamed_answer(self):
        result, contexts, events = self.run_turn([
            ('ask ["我想选择建筑红线。", "请推荐医院案例。", "请推荐医院案例。"]', "请告诉我医院类型。")
        ], boundary=None)
        self.assertEqual(result["suggestions"], ["我想选择建筑红线。", "请推荐医院案例。"])
        self.assertEqual([e["text"] for e in events if e["kind"] == "text_delta"], ["请告诉我医院类型。"])
        self.assertFalse(any(e.get("event") == "call" for e in events))

    def test_suggestions_keep_only_recognized_native_actions(self):
        result, _, events = self.run_turn([
            ('ask [{"text":"我要选择边界","action":"pick_boundary"},'
             '{"text":"上传任务书","action":"attach_brief"},{"text":"继续分析","action":"generate"}]', "请补充资料。")
        ], boundary=None, client_actions=True)
        self.assertEqual(result["suggestions"], [
            {"text": "我要选择边界", "action": "pick_boundary"},
            {"text": "上传任务书", "action": "attach_brief"}, "继续分析"])
        self.assertFalse(any(e.get("event") == "call" for e in events))

    def test_case_lookup_and_requirements_can_be_dispatched_in_either_order(self):
        draft = {"rooms": [{"id": "R1", "name": "候诊区"}]}
        report = {"options": [{"name": "医院案例", "url": "https://example.org/case"}], "gaps": []}
        with patch("agents.requirements.actions.recommend_cases", return_value=report), patch("agents.requirements.actions.draft_program", return_value=draft):
            for actions in [("recommend_cases", "propose"), ("propose", "recommend_cases")]:
                _, contexts, events = self.run_turn([(a, "准备下一步。") for a in actions] + [("final", "已整理。")])
                self.assertEqual([e["action"] for e in events if e.get("event") == "call"], list(actions))
                transfers = [e["handoff"] for e in events if "handoff" in e]
                self.assertEqual([(t["from"], t["to"]) for t in transfers],
                                 [("mediplan", "requirements"), ("requirements", "mediplan")] * 2)
                self.assertEqual([t["id"] for t in transfers], [actions[0], actions[0], actions[1], actions[1]])
                self.assertEqual([o["action"] for o in contexts[-1]["observations"]], list(actions))

    def test_sent_local_intent_can_request_picker_without_delegation(self):
        result, contexts, events = self.run_turn([("pick_boundary", "请在 Rhino 选取新轮廓。")],
                                                  client_actions=True)
        self.assertEqual(result["action"], "pick_boundary")
        self.assertIn("pick_boundary", contexts[0]["available"])
        self.assertFalse(any(e.get("event") == "call" for e in events))
