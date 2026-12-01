import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from agents.requirements.actions import execute_action
from agents.requirements.design_research import design_research
from agents.requirements.floor_requirements import new_draft, process
from domain.inputs import DesignError
from orchestration.coordinator import InvalidDecision, available, coordinate
from tools.floor_cases import recommend_cases
from tools.floor_standards import retrieve_standards


class DesignResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.floor = new_draft(Path(__file__).resolve().parents[3] / "b-任务书/片区综合医院建筑设计任务书.docx")

    def test_empty_start_and_confirmed_generation(self):
        with patch("orchestration.coordinator.stream_chat", side_effect=AssertionError):
            result = coordinate(None, {"message": "请帮我生成门诊平面。", "client_actions": True}, lambda _: None)
            self.assertTrue(result["awaiting_research_scope"])
            self.assertEqual(result["action"], "ask")
            ready = dict(message="按已确认清单生成平面", boundary=[[0, 0], [4, 0], [4, 4], [0, 0]],
                         program={"rooms": [{"id": "R1"}]}, program_confirmed=True, client_actions=True)
            self.assertEqual(coordinate(None, ready, lambda _: None)["action"], "generate_plan")
            for changes in ({"program_confirmed": False}, {"boundary": None}, {"message": "能不能先不生成平面？"},
                            {"floor": {"blockers": []}}):
                self.assertNotIn("generate_plan", available(ready | changes, set()))

    def test_boundary_order_and_conflict_keep_land_and_entrances(self):
        base = self.floor["site"]
        footprint = [[50,35],[140,35],[140,85],[50,85],[50,35]]
        after = process(dict(action="edit_site", draft=self.floor, footprint_m=footprint))["draft"]
        with patch("agents.requirements.actions.extract_upload", return_value=dict(status="floor_draft", draft=self.floor)):
            _, result = execute_action("extract", None, dict(upload={}, building_footprint=footprint), lambda _: None)
        before = result["draft"]
        self.assertEqual(before["site"], after["site"])
        with self.assertRaises(DesignError):
            process(dict(action="confirm_site", draft=after))
        for choice, expected in (("current", base["footprint"]["ring_m"]), ("rhino", footprint)):
            site = process(dict(action="edit_site", draft=after, footprint_choice=choice))["draft"]["site"]
            self.assertEqual(site["footprint"]["ring_m"], expected)
            self.assertEqual((site["redline"], site["entries"]), (base["redline"], base["entries"]))
        with patch("agents.requirements.actions.extract_upload", return_value=dict(status="floor_draft", draft=self.floor)):
            _, legacy = execute_action("extract", None, dict(upload={}, site_redline=footprint), lambda _: None)
        self.assertEqual(legacy["draft"]["site"], base)

    def test_completed_results_survive_reading_failure_and_floor_review(self):
        events = []
        with patch("tools.floor_cases.fetch", side_effect=OSError), patch(
            "agents.requirements.design_research.retrieve_standards", return_value={"clauses": [], "gaps": ["原页待核对"]}
        ), patch("agents.requirements.design_research.ask_json", side_effect=DesignError("中断")):
            state = dict(floor=copy.deepcopy(self.floor))
            report, result = design_research(None, state, events.append)
        self.assertIn("reading_gap", report)
        complete = [e for e in events if e["status"] == "completed"]
        self.assertEqual([e["tool"] for e in complete], ["recommend_cases", "retrieve_standards"])
        self.assertTrue(all("cases" not in e and "standards" not in e for e in events if e["status"] == "running"))
        self.assertEqual(len(complete[0]["cases"]["options"]), 5)
        self.assertEqual(report["cases"], result["draft"]["cases"])
        self.assertFalse(result["draft"]["approvals"])

    def test_explicit_land_conflict_preserves_document_until_choice(self):
        root = self.floor["site"]
        line = [[0,0],[210,0],[210,120],[0,120],[0,0]]
        with patch("agents.requirements.actions.extract_upload", return_value=dict(status="floor_draft", draft=self.floor)):
            _, result = execute_action("extract", None, dict(upload={}, explicit_boundary_roles=True, site_redline=line),
                                       lambda _: None)
        draft = result["draft"]
        self.assertEqual(draft["site"]["entries"], root["entries"])
        self.assertEqual(draft["site"]["redline"], root["redline"])
        self.assertEqual(draft["site"]["pending_redline_m"], line)
        corrected = process(dict(action="edit_site", draft=draft, redline_choice="rhino"))["draft"]["site"]
        self.assertEqual(corrected["redline"]["ring_m"], line)
        self.assertEqual(corrected["footprint"], root["footprint"])

    def test_case_limit_is_a_ceiling_with_provenance_and_gaps(self):
        with patch("tools.floor_cases.fetch", side_effect=OSError):
            results = recommend_cases({}, ["https://www.archdaily.cn/project-1"])
        self.assertEqual(results["options"], [])
        self.assertTrue(results["gaps"])

    def test_targeted_case_request_uses_scope_and_names_uncovered_type(self):
        project = dict(hospital_type="儿童医院", location="上海", construction="新建", floor="首层", scale="150床")
        with patch("agents.requirements.actions.research_scope", return_value=(project, [])), patch(
            "agents.requirements.actions.recommend_cases", return_value={"options": []}
        ) as search:
            execute_action("recommend_cases", None, {"message": "找上海儿童医院案例"}, lambda _: None)
        self.assertEqual(search.call_args.args[0], project)
        report = retrieve_standards(project, ["儿科"])
        self.assertFalse(report["clauses"])
        self.assertIn("适用依据尚待核对", report["gaps"][0])

    def test_direct_start_handoff_keeps_individual_case_and_norm_gaps(self):
        evidence = dict(cases={"options":[dict(id="a", name="医院甲", highlight="医技靠近门诊。", source="project_page")]},
                        standards={"clauses": [], "gaps": ["待核对所在地。"]},
                        reading=dict(case_id="a", interpretation="可以比较步行距离。", design_question="入口在哪里？"))
        with patch("orchestration.coordinator.invoke_action", return_value=(evidence, {}, {"research":evidence})), patch(
            "orchestration.coordinator.stream_chat", side_effect=AssertionError
        ):
            result = coordinate(None, dict(message="直接生成", awaiting_research_scope=True,
                history=[{"user":"生成平面", "assistant":"要做哪类门诊？"}]), lambda _: None)
        for text in ("医院甲", "入口在哪里", "待核对所在地", "192 m²"):
            self.assertIn(text, result["message"])

    def test_partial_reply_after_search_does_not_repeat_tools(self):
        evidence = {"cases": {"options": []}, "standards": {"clauses": []}}
        with patch("orchestration.coordinator.invoke_action", return_value=(evidence, {}, {})) as task, patch(
            "orchestration.coordinator.stream_chat", side_effect=DesignError("模型回复未完整返回")):
            result = coordinate(None, {"history": [{"user": "生成平面", "assistant": "请说明规模。"}],
                                      "message": "直接生成"}, lambda _: None)
        task.assert_called_once()
        self.assertEqual(result["status"], "partial")
        self.assertIn("调研", result["message"])

    def test_failed_decision_repair_keeps_completed_research(self):
        evidence = {"cases": {"options": []}, "standards": {"clauses": []}}
        with patch("orchestration.coordinator.invoke_action", return_value=(evidence, {}, {})) as task, patch(
            "orchestration.coordinator.stream_chat", side_effect=InvalidDecision("动作无法识别")
        ), patch("orchestration.coordinator.ask_json", side_effect=DesignError("连接超时")):
            source = {"message": "直接生成", "history": [{"user": "生成平面", "assistant": "医院规模？"}]}
            result = coordinate(None, source, lambda _: None)
        task.assert_called_once()
        self.assertEqual(result["status"], "partial")
        self.assertIn("调研", result["message"])
