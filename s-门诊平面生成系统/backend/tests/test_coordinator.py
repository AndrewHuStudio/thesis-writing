import json
import unittest
from unittest.mock import patch

from integrations.chat_stream import IncompleteModelReply
from orchestration.coordinator import coordinate, invoke_action
from agents.requirements.floor_requirements import process
from domain.inputs import DesignError


RING = [[0, 0], [24, 0], [20, 12], [0, 12], [0, 0]]
DECISION = {
    "question": "这次先推演哪个门诊单元？",
    "reason": "当前任务还没确定试排范围。",
    "blocked_action": "propose",
    "options": [{"label": "先推演儿科", "effect": "以儿科为试排范围。"},
                {"label": "先推演综合门诊", "effect": "以综合门诊为试排范围。"}],
}
ASSUMPTION = {"kind": "assumption", "reason": "按初步服务需求暂拟。"}
FLOOR_PROPOSAL = {
    "departments": [{"id": "M", "name": "公共门诊", "gross_m2": 180, "basis": ASSUMPTION}],
    "spaces": [
        {"id": "M01", "department": "M", "name": "候诊区", "count": 1, "target_net_m2": 48,
         "basis": {"kind": "case", "ref": "case-1", "quote": "门诊入口与候诊相邻", "reason": "入口附近设置候诊。"}},
        {"id": "M02", "department": "M", "name": "诊室", "count": 3, "target_net_m2": 16, "basis": ASSUMPTION},
        {"id": "M03", "department": "M", "name": "临时储物", "count": 1, "target_net_m2": 8, "basis": ASSUMPTION},
    ],
    "routes": [{"name": "普通门诊", "instructions": "到达、候诊、就诊。", "basis": ASSUMPTION,
                "paths": [{"name": "普通就诊", "steps": [{"activity": "候诊", "space_ids": ["M01"]},
                                                       {"activity": "就诊", "space_ids": ["M02"]}]}]}],
    "conditions": [{"text": "接诊规模待核对。", "basis": ASSUMPTION}],
    "pending": [{"question": "早高峰接诊量是多少？", "impact": "影响候诊和诊室数量。"}],
}
CASE_REPORT = {"options": [{"id": "case-1", "name": "医院案例", "highlight": "门诊入口与候诊相邻。"}]}


def floor_receipt(events):
    return next(e["result"] for e in events if e.get("event") == "returned" and e["action"].endswith("_floor"))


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

    def test_decision_card_waits_and_only_blocks_the_dependent_action(self):
        result, _, events = self.run_turn([("measure", "我先核对边界。"),
            ("request_decision " + json.dumps(DECISION, ensure_ascii=False), "边界已核对。")],
            decision_cards=True)
        self.assertEqual(result["status"], "awaiting_decision")
        self.assertEqual(result["suggestions"], [])
        pending = result["decision"]
        self.assertEqual(pending["request"], "测试请求")
        self.assertEqual([option["id"] for option in pending["options"]], ["1", "2"])
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["measure"])

        result, calls, events = self.run_turn([("measure", "先看面积。"), ("final", "已核对面积。")],
            message="我先核对面积", decision_cards=True, pending_decision=pending)
        self.assertEqual(calls[0]["pending_decision"], pending)
        self.assertNotIn("propose", calls[0]["available"])
        self.assertNotIn("request_decision", calls[0]["available"])
        self.assertNotIn("decision_acknowledged", result)
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["measure"])

    def test_decision_answer_resumes_the_task_with_original_context(self):
        waiting, _, _ = self.run_turn([("request_decision " + json.dumps(DECISION, ensure_ascii=False), "请确定范围。")],
            message="帮我拟一份试排清单", decision_cards=True)
        pending = waiting["decision"]
        answer = dict(id=pending["id"], option_id="1")
        with patch("agents.requirements.actions.draft_program", return_value={"rooms": []}) as draft:
            result, calls, events = self.run_turn([("propose", "按儿科拟定清单。"), ("final", "已拟定。")],
                decision_cards=True, pending_decision=pending, decision_answer=answer)
        self.assertEqual(result["decision_acknowledged"], pending["id"])
        self.assertEqual(calls[0]["message"], "先推演儿科")
        self.assertEqual(calls[0]["answered_decision"]["request"], "帮我拟一份试排清单")
        self.assertEqual(json.loads(draft.call_args.args[-1])["answered_decision"]["answer"], "先推演儿科")
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["propose"])

        result, calls, _ = self.run_turn([("final", "按你的补充继续。")], decision_cards=True,
            pending_decision=pending, decision_answer=dict(id=pending["id"], text="先考虑发热门诊"))
        self.assertEqual(calls[0]["message"], "先考虑发热门诊")
        self.assertEqual(result["decision_acknowledged"], pending["id"])

        for unaccepted in (dict(id="expired", option_id="1"), dict(id=pending["id"], option_id="9")):
            with self.subTest(answer=unaccepted), self.assertRaises(DesignError):
                self.run_turn([], decision_cards=True, pending_decision=pending, decision_answer=unaccepted)

    def test_failed_continuation_keeps_decision_available_for_retry(self):
        waiting, _, _ = self.run_turn([("request_decision " + json.dumps(DECISION, ensure_ascii=False), "请确定范围。")],
            decision_cards=True)
        pending = waiting["decision"]
        with patch("agents.requirements.actions.draft_program", side_effect=DesignError("工具失败")):
            result, _, _ = self.run_turn([("propose", "开始拟清单。"), ("final", "这次拟定失败。")],
                decision_cards=True, pending_decision=pending, decision_answer=dict(id=pending["id"], option_id="1"))
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("decision_acknowledged", result)

    def test_a_pending_generation_decision_pauses_the_direct_start(self):
        waiting, _, _ = self.run_turn([("request_decision " + json.dumps(
            dict(DECISION, blocked_action="generate_plan"), ensure_ascii=False), "请先确定方向。")],
            decision_cards=True)
        result, contexts, events = self.run_turn([], decision_cards=True, client_actions=True,
            pending_decision=waiting["decision"], message="生成平面", program={"rooms": []}, program_confirmed=True)
        self.assertEqual(result["action"], "ask")
        self.assertIn("待决问题", result["message"])
        self.assertFalse(contexts)
        self.assertFalse(any(e.get("event") == "call" for e in events))

    def test_delegate_then_reinspect_before_answering(self):
        draft = {"rooms": [{"id": "R1", "name": "候诊区", "min_area_m2": 20, "max_area_m2": 30}]}
        with patch("agents.requirements.actions.draft_program", return_value=draft):
            result, contexts, events = self.run_turn([("propose", "先拟清单。"), ("inspect", "我再查清单。"),
                                                      ("final", "候诊区建议 20 至 30 平方米。")])
        self.assertEqual(contexts[-1]["observations"][-1]["result"]["spaces"][0]["min_area_m2"], 20)
        self.assertEqual([e["delegated"] for e in events if e.get("event") == "call"], [True, False])
        self.assertTrue(any(e.get("tools") == ["draft_program"] for e in events))
        self.assertEqual(next(e["summary"] for e in events if e.get("event") == "returned"),
                         "已拟定 1 项空间配置，待设计者核对")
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
        self.assertEqual(set(contexts[1]["available"]), {"ask", "final", "inspect", "measure",
                                                         "recommend_cases", "retrieve_standards"})
        self.assertEqual(contexts[1]["observations"][0]["result"]["error"], "一条流线缺少原文")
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
        self.assertEqual(next(e["summary"] for e in events if e.get("event") == "returned"), "本次未找到可核对的案例")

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

    def test_floor_request_carries_returned_cases_and_does_not_create_a_zone_draft(self):
        zone_draft = {"rooms": [{"id": "R1", "name": "候诊区"}]}
        history = [{"event": "boundary_selected", "assistant": "已核对建筑外轮廓。"},
                   {"user": "我想找些案例", "assistant": "可以参考门诊入口旁的候诊组织。"},
                   {"user": "帮我编首层需求", "assistant": "已了解你要编制整层需求。"}]
        with patch("agents.requirements.actions.recommend_cases", return_value=CASE_REPORT), patch(
            "agents.requirements.actions.draft_program"
        ) as zone, patch("agents.requirements.floor_composition.ask_json", return_value=FLOOR_PROPOSAL) as model:
            result, contexts, events = self.run_turn([
                ("recommend_cases", "补查入口组织案例。"), ("propose_floor", "我已经生成了草稿。"),
                ("final", "请核对首层草稿。")],
                message="我没有任务书，你来编", history=history, program=zone_draft,
                boundary=[[0, 0], [24, 0], [24, 12], [0, 12], [0, 0]], building_footprint=RING,
                explicit_boundary_roles=True)
        zone.assert_not_called()
        self.assertEqual(contexts[0]["current_draft_scope"], "zone")
        self.assertEqual(contexts[1]["prior_case_report"], CASE_REPORT)
        self.assertEqual(result["status"], "completed")
        sent = model.call_args.args[2]
        self.assertEqual(list(sent["previous_user_requests"].values()), ["我想找些案例", "帮我编首层需求"])
        self.assertEqual(sent["message"], "我没有任务书，你来编")
        self.assertIsNone(sent["current"])
        self.assertEqual(sent["materials"]["program"], zone_draft)
        self.assertEqual(sent["geometry"]["footprint_area_m2"], 264)
        receipt = floor_receipt(events)
        floor = receipt["draft"]
        self.assertEqual(receipt["status"], "floor_update")
        self.assertEqual(floor["site"]["footprint"]["ring_m"], RING)
        self.assertIsNone(floor["site"]["redline"])
        self.assertEqual(floor["area_account"]["scheduled_net_m2"], 104)
        self.assertEqual(floor["area_account"]["shared_m2"], 84)
        self.assertEqual(floor["spaces"][0]["composition_basis"]["quote"], "门诊入口与候诊相邻")
        self.assertEqual(floor["spaces"][0]["composition_area_basis"]["kind"], "assumption")
        self.assertEqual(floor["design_notes"][0]["text"], "接诊规模待核对。")
        self.assertEqual(floor["cases"]["selected"], [])
        self.assertEqual(floor["status"], "draft")
        self.assertIn("医院案例", contexts[-1]["observations"][-1]["result"]["draft_summary"])
        resumed = process({"action": "resume", "draft": floor})["draft"]
        self.assertEqual(resumed["route_tasks"], floor["route_tasks"])
        self.assertFalse(any(event.get("text") == "我已经生成了草稿。" for event in events))
        self.assertEqual([event["action"] for event in events if event.get("event") == "call"],
                         ["recommend_cases", "propose_floor"])

    def starting_floor(self):
        with patch("agents.requirements.floor_composition.ask_json", return_value=FLOOR_PROPOSAL):
            _, _, events = self.run_turn([("propose_floor", "编制首层。"), ("final", "请核对首层草稿。")],
                                         case_report=CASE_REPORT)
        return floor_receipt(events)["draft"]

    def test_floor_result_can_be_inspected_before_finishing_without_search(self):
        with patch("agents.requirements.floor_composition.ask_json", return_value=FLOOR_PROPOSAL), patch(
            "agents.requirements.actions.recommend_cases"
        ) as search:
            result, contexts, events = self.run_turn([("propose_floor", "编制首层。"),
                ("inspect", "核对草稿。"), ("final", "首层清单已核对。")], case_report=CASE_REPORT)
        search.assert_not_called()
        self.assertEqual([event["action"] for event in events if event.get("event") == "call"],
                         ["propose_floor", "inspect"])
        self.assertEqual(contexts[1]["current_draft_scope"], "floor")
        self.assertEqual(contexts[1]["observations"][0]["result"]["space_count"], 3)
        self.assertNotIn("revise_floor", contexts[1]["available"])
        self.assertEqual(result["message"], "首层清单已核对。")

    def test_incomplete_route_is_repaired_and_saved_draft_survives_summary_failure(self):
        events = []
        with patch("orchestration.coordinator.stream_chat", side_effect=IncompleteModelReply("模型回复中断")), patch(
            "orchestration.coordinator.ask_json", side_effect=[
                {"action": "propose_floor", "message": "编制首层。"}, DesignError("模型服务仍不可用")]
        ), patch("agents.requirements.floor_composition.ask_json", return_value=FLOOR_PROPOSAL) as compose:
            result = coordinate(None, {"message": "编首层需求", "boundary": RING, "case_report": CASE_REPORT},
                                events.append)
        compose.assert_called_once()
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["propose_floor"])
        self.assertEqual(floor_receipt(events)["draft"]["area_account"]["scheduled_net_m2"], 104)
        self.assertEqual(result["status"], "partial")
        self.assertIn("医院案例", result["message"])
        self.assertIn("后续答复中断", result["message"])

    def test_floor_decision_pauses_writes_and_passes_selection_to_composition(self):
        card = dict(DECISION, blocked_action="propose_floor")
        waiting, _, _ = self.run_turn([("request_decision " + json.dumps(card), "请先选范围。")],
            message="先确定首层按哪类门诊编制，由我选择。", decision_cards=True)
        pending = waiting["decision"]
        _, contexts, _ = self.run_turn([("measure", "核对面积。"), ("final", "边界已核对。")],
            message="先告诉我边界面积", decision_cards=True, pending_decision=pending)
        self.assertNotIn("propose_floor", contexts[0]["available"])
        self.assertNotIn("propose", contexts[0]["available"])
        with patch("agents.requirements.floor_composition.ask_json", return_value=FLOOR_PROPOSAL) as compose:
            result, _, _ = self.run_turn([("propose_floor", "按决定拟稿。"), ("final", "草稿已编制。")],
                decision_cards=True, pending_decision=pending,
                decision_answer={"id": pending["id"], "option_id": "1"}, case_report=CASE_REPORT)
        self.assertEqual(result["decision_acknowledged"], pending["id"])
        self.assertIn(pending["options"][0]["label"], str(compose.call_args.args[2]))

    def test_floor_revision_reuses_previous_ids_and_explains_multiple_edits(self):
        floor = self.starting_floor()
        case_report = {"options": [{"id": "case-1", "name": "新找到的案例", "highlight": "设置公共卫生间。"}]}
        user_basis = {"kind": "user", "ref": "message", "reason": "按本轮要求将候诊调到 52 m²。"}
        edits = {"spaces": [{"id": "M01", "target_net_m2": 52, "basis": user_basis, "area_basis": user_basis},
                            {"id": "M04", "department": "M", "name": "卫生间", "count": 1, "target_net_m2": 12,
                             "basis": {"kind": "case", "ref": "case-2", "quote": "设置公共卫生间", "reason": "补公共卫生间。"}}],
                 "remove_spaces": [{"id": "M03", "basis": ASSUMPTION}]}
        with patch("agents.requirements.floor_composition.ask_json", return_value=edits) as model:
            result, contexts, events = self.run_turn([("revise_floor", "沿用当前草稿。"), ("final", "草稿已补全。")],
                message="继续补全，候诊调到52平方米，去掉临时储物", floor=floor, case_report=case_report, boundary=None)
        self.assertEqual(contexts[0]["current_draft_scope"], "floor")
        self.assertNotIn("propose", contexts[0]["available"])
        self.assertNotIn("propose_floor", contexts[0]["available"])
        sent = model.call_args.args[2]
        self.assertEqual(sent["current"]["spaces"], floor["spaces"])
        self.assertEqual([case["id"] for case in sent["cases"]], ["case-1", "case-2"])
        receipt = floor_receipt(events)
        revised = receipt["draft"]
        self.assertEqual(result["status"], "completed")
        self.assertEqual(revised["project"], floor["project"])
        self.assertEqual(revised["source"], floor["source"])
        self.assertEqual(revised["site"]["footprint"], floor["site"]["footprint"])
        self.assertEqual(revised["route_tasks"], floor["route_tasks"])
        self.assertEqual([row["id"] for row in revised["spaces"]], ["M01", "M02", "M04"])
        self.assertEqual([row["id"] for row in floor["spaces"]], ["M01", "M02", "M03"])
        self.assertEqual(revised["spaces"][0]["target_net_m2"], 52)
        self.assertEqual(revised["spaces"][0]["composition_basis"]["case_name"], "医院案例")
        self.assertEqual(revised["spaces"][0]["composition_area_basis"]["kind"], "user")
        self.assertEqual(revised["area_account"]["scheduled_net_m2"], 112)
        self.assertEqual([(c["operation"], c["id"]) for c in receipt["changes"]],
                         [("修改", "M01"), ("新增", "M04"), ("删除", "M03")])
        self.assertEqual(revised["composition_changes"], receipt["changes"])
        self.assertEqual(receipt["changes"][0]["before"], {"target_net_m2": 48})
        summary = contexts[-1]["observations"][-1]["result"]["draft_summary"]
        self.assertIn("新找到的案例", summary)
        self.assertIn("48 m² → 52 m²", summary)

    def test_invalid_floor_edit_keeps_original_and_returns_no_draft(self):
        floor = self.starting_floor()
        original = json.dumps(floor, sort_keys=True)
        edits = {"spaces": [{"id": "M01", "target_net_m2": 65, "basis": ASSUMPTION}],
                 "remove_spaces": [{"id": "M02", "basis": ASSUMPTION}]}
        with patch("agents.requirements.floor_composition.ask_json", return_value=edits) as model:
            result, contexts, events = self.run_turn([("revise_floor", "沿用当前草稿。"),
                ("final", "流线仍引用待删除空间，已保留原稿。")], floor=floor)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(result["status"], "failed")
        self.assertIn("仍引用待删除空间", result["message"])
        self.assertIn("仍引用待删除空间", contexts[-1]["observations"][0]["result"]["error"])
        self.assertEqual(json.dumps(floor, sort_keys=True), original)
        self.assertFalse(any(e.get("event") == "returned" for e in events))
        self.assertTrue(any(e.get("event") == "failed" for e in events))

    def test_unverified_case_quote_can_be_corrected_without_replacing_site_redline(self):
        invalid = dict(FLOOR_PROPOSAL, spaces=[dict(FLOOR_PROPOSAL["spaces"][0],
                       basis=dict(FLOOR_PROPOSAL["spaces"][0]["basis"], quote="案例中没有这句话"))])
        with patch("agents.requirements.floor_composition.ask_json", side_effect=[invalid, FLOOR_PROPOSAL]) as model:
            result, _, events = self.run_turn([("propose_floor", "编制首层。"), ("final", "草稿已编制。")],
                case_report=CASE_REPORT, explicit_boundary_roles=True, site_redline=RING, example_boundary=True)
        self.assertIn("逐字摘自", model.call_args.args[2]["validation_feedback"])
        self.assertEqual(result["status"], "completed")
        draft = floor_receipt(events)["draft"]
        self.assertEqual(draft["site"]["redline"]["ring_m"], RING)
        self.assertIsNone(draft["site"]["footprint"])
        self.assertIsNone(draft["budget"]["total_m2"])

    def test_empty_case_search_keeps_previous_references_available_for_zone_drafting(self):
        case_report = {"options": [{"name": "已有案例"}]}
        with patch("agents.requirements.actions.recommend_cases", return_value={"options": []}), patch(
            "agents.requirements.actions.draft_program", return_value={"rooms": []}
        ) as draft:
            self.run_turn([("recommend_cases", "找更多案例。"), ("propose", "拟定单区清单。"),
                           ("final", "单区清单已拟定。")], case_report=case_report)
        self.assertEqual(json.loads(draft.call_args.args[-1])["参考案例（仅作设计建议）"], case_report)

    def test_sent_local_intent_can_request_picker_without_delegation(self):
        result, contexts, events = self.run_turn([("pick_boundary", "请在 Rhino 选取新轮廓。")],
                                                  client_actions=True)
        self.assertEqual(result["action"], "pick_boundary")
        self.assertIn("pick_boundary", contexts[0]["available"])
        self.assertFalse(any(e.get("event") == "call" for e in events))
