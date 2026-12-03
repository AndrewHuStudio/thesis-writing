"""Replay a hospital-scale design brief through the same graph as Studio."""

import unittest
from unittest.mock import patch

from agents.requirements.design_research import case_search_queries
from agents.requirements.floor_composition import compose_floor
from domain.inputs import DesignError
from orchestration.coordinator import available, prepare_floor_requirements
from orchestration.mediplan import execute_turn


BRIEF = {"message": "我选综合医院，约500床", "history": [
    {"user": "我想做一个医院的平面布局，请给我一些思路", "assistant": "请说明医院类型和规模。"}]}


class HospitalPlanningTests(unittest.TestCase):
    def test_scale_answer_researches_then_drafts_floor_and_explores_its_topology(self):
        proposal = dict(blocks=[dict(id="M", name="门诊", gross_m2=180, reason="入口设置候诊", case_id="case-1",
                                     rooms=[["M01","候诊区",1,48],["M02","诊室",3,16]])],
                        routes=[dict(name="普通门诊", stops=[["候诊","M01"],["就诊","M02"]])])
        site = [[0, 0], [60, 0], [60, 40], [0, 40], [0, 0]]
        source = dict(BRIEF, history=[dict(user="请调研后拟一份首层清单并探索拓扑", assistant="医院类型和规模？")], site_redline=site, building_setback=[[5,5],[55,5],[55,35],[5,35],[5,5]],
                      explicit_boundary_roles=True)
        decisions = iter(["design_research", "propose_floor", "start_topology"])
        def route(config, instruction, data, publish, *, reader):
            action = next(decisions)
            self.assertIn(action, data["available"])
            return reader(iter([action + "\n按已委托的目标推进。"]), publish)
        with patch("orchestration.mediplan.api_config", return_value=object()), patch(
                "orchestration.coordinator.stream_chat", side_effect=route), patch(
                "agents.requirements.design_research.ask_json", side_effect=[
                    dict(hospital_type="综合医院", scale="约500床"), dict(queries=["500床 门诊 首层"]),
                    DesignError("解读失败")]), patch(
                "agents.requirements.design_research.recommend_cases", return_value=dict(options=[
                    dict(id="case-1", name="参考医院", highlight="入口旁设候诊", url="https://example.org/project")], gaps=[])), patch(
                "agents.requirements.design_research.retrieve_standards", return_value=dict(clauses=[], gaps=["缺项目所在地"])), patch(
                "agents.requirements.floor_composition.stream_object", return_value=proposal) as compose:
            result = execute_turn(source, True, lambda _: None)
        self.assertEqual([s["node"] for s in result["steps"]], ["design_research", "propose_floor", "coordinate", "topology"])
        artifacts = result["artifacts"]
        self.assertNotIn("program", artifacts)
        self.assertEqual(artifacts["floor"]["project"]["beds"], 500)
        self.assertEqual(artifacts["floor"]["project"]["scale"], "约500床")
        self.assertTrue(artifacts["research"]["reading_gap"])
        self.assertEqual(artifacts["floor"]["departments"][0]["composition_basis"]["quote"], "入口旁设候诊")
        self.assertEqual(compose.call_args.args[2]["geometry"]["buildable_area_m2"], 1500)
        self.assertIn("M01", {n["id"] for n in artifacts["topology"]["nodes"]})
        self.assertIsNone(artifacts["topology"]["handoff"])
        revision = prepare_floor_requirements("revise_floor", dict(artifacts, message="结合图谱调整首层配置"), [])
        self.assertEqual(revision["exploratory_topology"]["access_gcn"]["status"], artifacts["topology"]["model_status"])
        artifacts["floor"]["spaces"][0]["count"] += 1
        self.assertFalse(prepare_floor_requirements("revise_floor", dict(artifacts, message="继续深化"), [])["exploratory_topology"])

    def test_project_scale_is_not_a_zone_but_a_requested_unit_stays_available(self):
        self.assertNotIn("propose", available(BRIEF, set()))
        self.assertIn("propose", available(dict(BRIEF, message="先帮我拟一个门诊单区的房间清单"), set()))
        advice = dict(BRIEF, history=[dict(user="我只想了解医院布局思路，不用拟稿", assistant="医院类型和规模？")])
        self.assertFalse({"propose", "propose_floor", "start_topology"} & available(advice, set()))
        draft_only = dict(BRIEF, history=[dict(user="先拟医院首层平面任务书，暂时不要出图")])
        self.assertIn("propose_floor", available(draft_only, set()))

    def test_outline_reconsiders_its_estimates_in_the_setback_and_keeps_unresolved_conflicts(self):
        setback = [[0,0],[10,0],[10,10],[0,10],[0,0]]
        request = dict(action="propose_floor", message="按当前退线推敲首层", building_setback=setback, exploratory_outline=True)
        for final_gross in (80, 150):
            def proposal(gross):
                return dict(blocks=[dict(id="M", name="门诊", gross_m2=gross, reason="候诊与分诊",
                                         rooms=[["M01","候诊",1,25],["M02","分诊",1,12]])],
                            routes=[dict(name="就诊", stops=[["分诊","M02"],["候诊","M01"]])])
            with self.subTest(final_gross=final_gross), patch("agents.requirements.floor_composition.stream_object",
                    side_effect=[proposal(150), proposal(final_gross)]) as model:
                draft, _ = compose_floor(None, request)
            self.assertIn("100 m²", model.call_args.args[2]["validation_feedback"])
            self.assertEqual(any("超出退线" in issue for issue in draft["review_issues"]), final_gross > 100)
            self.assertIsNone(draft["budget"]["total_m2"])

    def test_one_unusable_search_phrase_does_not_block_the_public_case_search(self):
        project = dict(hospital_type="综合医院", scale="约500床")
        for terms in (["500床 综合医院 门诊首层", "https://private.example/secret"], [], None):
            with self.subTest(terms=terms), patch("agents.requirements.design_research.ask_json", return_value={"queries": terms}):
                queries = case_search_queries(object(), BRIEF, project)
                self.assertFalse(any("private" in q for q in queries))
                if terms:
                    self.assertTrue(any("门诊首层" in q for q in queries))
