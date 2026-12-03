import copy
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from agents.requirements.actions import execute_action
from agents.requirements.design_research import design_research
from agents.requirements.floor_requirements import new_draft, process
from domain.inputs import DesignError
from integrations.web_search import authorization, search_urls
from orchestration.coordinator import InvalidDecision, available, coordinate
from tools.floor_cases import DOMAINS, read_case, recommend_cases
from tools.floor_standards import retrieve_standards


SEARCH_CONFIG = ("test-id", "test-key")


def search_response(**result):
    return BytesIO(json.dumps({"Response": result}).encode())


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
        url = "https://www.archdaily.com/zh/123456/verified-project"
        item = dict(name="门诊项目", url=url, highlight="门诊入口连接分诊与公共候诊区。", source="project_page")
        with patch("tools.floor_cases.search_config", return_value=SEARCH_CONFIG), patch(
            "tools.floor_cases.search_urls", return_value=[url]
        ), patch(
            "tools.floor_cases.read_case", return_value=item
        ), patch(
            "agents.requirements.design_research.retrieve_standards", return_value={"clauses": [], "gaps": ["原页待核对"]}
        ), patch("agents.requirements.design_research.ask_json", side_effect=DesignError("中断")):
            state = dict(floor=copy.deepcopy(self.floor))
            report, result = design_research(None, state, events.append)
        self.assertIn("reading_gap", report)
        complete = [e for e in events if e["status"] == "completed"]
        self.assertEqual([e["tool"] for e in complete], ["recommend_cases", "retrieve_standards"])
        self.assertTrue(all("cases" not in e and "standards" not in e for e in events if e["status"] == "running"))
        previews = [e["case_preview"] for e in events[:events.index(complete[0])] if "case_preview" in e]
        self.assertEqual(previews, complete[0]["cases"]["options"])
        self.assertEqual(len(complete[0]["cases"]["options"]), 1)
        self.assertEqual(report["cases"], result["research"]["cases"])
        self.assertNotIn("draft", result)
        self.assertEqual(state["floor"], self.floor)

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
        with patch("tools.floor_cases.fetch", side_effect=OSError), patch("tools.floor_cases.search_config") as config:
            results = recommend_cases({}, ["https://www.archdaily.cn/project-1"])
        config.assert_not_called()
        self.assertEqual(results["options"], [])
        self.assertTrue(results["gaps"])

    def test_empty_web_search_does_not_read_fixed_projects_or_return_examples(self):
        with patch("tools.floor_cases.search_config", return_value=SEARCH_CONFIG), patch(
            "integrations.web_search.build_opener"
        ) as opener, patch(
            "tools.floor_cases.read_case"
        ) as read:
            opener.return_value.open.side_effect = lambda *args, **kwargs: search_response(Pages=[])
            result = recommend_cases({})
        self.assertEqual(opener.return_value.open.call_count, len(DOMAINS))
        read.assert_not_called()
        self.assertEqual(result["options"], [])
        self.assertIn("未找到", result["gaps"][0])

    def test_web_search_failure_reports_failure_without_project_reads(self):
        with patch("tools.floor_cases.search_config", return_value=SEARCH_CONFIG), patch(
            "integrations.web_search.build_opener"
        ) as opener, patch(
            "tools.floor_cases.read_case"
        ) as read:
            opener.return_value.open.side_effect = OSError("private transport details")
            result = recommend_cases({})
        read.assert_not_called()
        self.assertEqual(result["options"], [])
        self.assertEqual(len(result["gaps"]), 1)
        self.assertIn("网页服务不可用", result["gaps"][0])
        self.assertNotIn("private", result["gaps"][0])

    def test_missing_search_secret_reports_exact_setting_without_network(self):
        with patch("integrations.web_search.local_settings", return_value=("test-id", "")), patch(
            "integrations.web_search.build_opener"
        ) as opener:
            result = recommend_cases({})
        opener.assert_not_called()
        self.assertEqual(result["options"], [])
        self.assertIn("TENCENTCLOUD_SECRET_KEY", result["gaps"][0])
        self.assertNotIn("test-id", result["gaps"][0])

    def test_search_signing_matches_tencent_v3_example(self):
        body = br'{"Limit": 1, "Filters": [{"Values": ["\u672a\u547d\u540d"], "Name": "instance-name"}]}'
        with patch.multiple("integrations.web_search", HOST="cvm.tencentcloudapi.com", SERVICE="cvm",
                            ACTION="DescribeInstances"):
            header = authorization(("AKID" + "*" * 32, "*" * 32), body, 1551113065)
        self.assertIn("/2019-02-25/cvm/tc3_request", header)
        self.assertTrue(header.endswith("10b1a37a7301a02ca19a647ad722d5e43b4b3cff309d421d85b46093f6ab6c4f"))

    def test_api_auth_error_does_not_echo_provider_message(self):
        with patch("integrations.web_search.build_opener") as opener:
            opener.return_value.open.return_value = search_response(
                Error={"Code": "AuthFailure.SignatureFailure", "Message": "private provider details"})
            with self.assertRaises(DesignError) as exc:
                search_urls(SEARCH_CONFIG, "医院 门诊", "gooood.cn")
        self.assertIn("鉴权失败", str(exc.exception))
        self.assertNotIn("private", str(exc.exception))

    def test_verified_web_case_is_kept_without_padding(self):
        url = "https://www.archdaily.com/zh/123456/verified-project"
        found = []

        pages = [json.dumps({"url": address}) for address in ("https://unapproved.example/page", url, url)]
        item = {"name": "网页案例", "url": url, "highlight": "候诊空间沿医疗街布置。", "source": "project_page"}
        with patch("tools.floor_cases.search_config", return_value=SEARCH_CONFIG), patch(
            "integrations.web_search.build_opener"
        ) as opener, patch(
            "tools.floor_cases.read_case", return_value=item
        ) as read:
            opener.return_value.open.side_effect = lambda *args, **kwargs: search_response(Pages=pages)
            result = recommend_cases({}, on_case=found.append)
        requests = [call.args[0] for call in opener.return_value.open.call_args_list]
        self.assertCountEqual([json.loads(req.data)["Site"] for req in requests], DOMAINS)
        for request in requests:
            self.assertEqual((request.get_method(), request.full_url), ("POST", "https://wsa.tencentcloudapi.com/"))
            self.assertEqual(request.get_header("X-tc-action"), "SearchPro")
            self.assertEqual(request.get_header("X-tc-version"), "2025-05-08")
            self.assertTrue(request.get_header("Authorization").startswith("TC3-HMAC-SHA256 Credential=test-id/"))
        read.assert_called_once_with(url)
        self.assertEqual(found, result["options"])
        self.assertEqual([row["url"] for row in found], [url])
        self.assertIn("在线项目页", result["gaps"][0])

    def test_partial_search_failure_keeps_verified_cases(self):
        url = "https://www.gooood.cn/verified-project.htm"

        def search(config, query, site):
            if site == "gooood.cn":
                return [url]
            raise DesignError("元宝搜索网页服务不可用。")

        row = dict(name="网页案例", url=url, highlight="入口与候诊区相连。", source="project_page")
        with patch("tools.floor_cases.search_config", return_value=SEARCH_CONFIG), patch(
            "tools.floor_cases.search_urls", side_effect=search
        ), patch("tools.floor_cases.read_case", return_value=row):
            result = recommend_cases({})
        self.assertEqual([case["url"] for case in result["options"]], [url])
        self.assertIn("部分网页搜索请求失败。", result["gaps"])

    def test_chat_case_request_searches_the_current_focus_even_with_a_saved_draft(self):
        message = "帮我找几个门诊案例，重点看入口、分诊、候诊和诊室是怎么串起来的"
        terms = ["门诊 入口 分诊 流线", "候诊 诊室 平面 布局"]
        for floor in (None, copy.deepcopy(self.floor)):
            with self.subTest(has_floor=floor is not None), patch(
                "agents.requirements.actions.research_scope", return_value=({}, [])
            ), patch("agents.requirements.design_research.ask_json", return_value={"queries": terms}) as plan, patch(
                "tools.floor_cases.search_config", return_value=SEARCH_CONFIG
            ), patch("tools.floor_cases.search_urls", return_value=[]) as search:
                report, _ = execute_action("recommend_cases", object(), {"message": message, "floor": floor}, lambda _: None)
            self.assertEqual(plan.call_args.args[2]["request"], message)
            actual = [call.args[1] for call in search.call_args_list]
            self.assertCountEqual([term for term in terms if any(term in query for query in actual)], terms)
            self.assertCountEqual([call.args[2] for call in search.call_args_list], DOMAINS)
            self.assertEqual(report["options"], [])

    def test_project_title_is_not_replaced_by_embedded_icon_title(self):
        html = """<title>某医院 | ArchDaily</title><svg><title>材料</title></svg>
                  <p>公共医疗街联系住院和医技，门诊患者由独立入口进入候诊区。</p>"""
        with patch("tools.floor_cases.fetch", return_value=html.encode()):
            result = read_case("https://www.archdaily.com/zh/123456/verified-project")
        self.assertEqual(result["name"], "某医院")
        self.assertIn("独立入口", result["highlight"])

    def test_research_checks_new_web_pages_and_keeps_approved_case_selection(self):
        floor = copy.deepcopy(self.floor)
        selected = {"id": "old", "name": "之前采用的案例", "highlight": "医疗街组织", "source": "reviewed_catalog"}
        floor["cases"] = {"status": "selected", "options": [selected], "selected": ["old"], "gaps": []}
        fresh = {"id": "case-1", "name": "本轮网页案例", "highlight": "门诊入口与候诊相邻", "source": "project_page"}
        found = {"status": "offered", "options": [fresh], "selected": [], "gaps": []}
        with patch("agents.requirements.design_research.recommend_cases", return_value=found) as lookup, patch(
            "agents.requirements.design_research.retrieve_standards", return_value={"clauses": [], "gaps": ["待核对"]}
        ), patch("agents.requirements.design_research.ask_json", return_value={
            "case_id": "case-1", "interpretation": "关注候诊位置", "design_question": "入口在哪一侧？"
        }):
            result, payload = design_research(None, {"floor": floor}, lambda _: None)
        lookup.assert_called_once()
        self.assertEqual(result["cases"], found)
        self.assertEqual(floor["cases"]["selected"], ["old"])
        self.assertNotIn("draft", payload)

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

    def test_research_result_leaves_related_checks_to_coordinator(self):
        evidence = {"cases": {"options": []}, "standards": {"clauses": [], "gaps": ["待核对所在地。"]}}
        events = []
        source = {"message": "先调研，再核对我选的轮廓", "boundary": [[0, 0], [20, 0], [20, 15], [0, 15], [0, 0]]}
        actions = iter(["design_research", "measure", "final"])

        def route(config, instruction, data, publish, *, reader):
            action = next(actions)
            if action == "measure":
                self.assertEqual(data["observations"][-1]["result"], evidence)
                self.assertIn("measure", data["available"])
                self.assertNotIn("recommend_cases", data["available"])
            return reader(iter([action + "\n", "按本轮要求继续。"]), publish)

        with patch("agents.requirements.actions.design_research", return_value=(evidence, {})), patch(
            "orchestration.coordinator.stream_chat", side_effect=route
        ):
            result = coordinate(None, source, events.append)
        self.assertEqual(result["status"], "completed")
        self.assertEqual([event["action"] for event in events if event.get("event") == "call"],
                         ["design_research", "measure"])

    def test_partial_reply_after_search_does_not_repeat_tools(self):
        evidence = {"cases": {"options": []}, "standards": {"clauses": []}}
        with patch("orchestration.coordinator.invoke_action", return_value=(evidence, {}, {})) as task, patch(
            "orchestration.coordinator.stream_chat", side_effect=DesignError("模型回复未完整返回")):
            result = coordinate(None, {"history": [{"user": "生成平面", "assistant": "请说明规模。"}],
                                       "message": "规模还没定，先做案例和规范调研。"}, lambda _: None)
        task.assert_called_once()
        self.assertEqual(result["status"], "partial")
        self.assertIn("调研", result["message"])

    def test_failed_decision_repair_keeps_completed_research(self):
        evidence = {"cases": {"options": []}, "standards": {"clauses": []}}
        with patch("orchestration.coordinator.invoke_action", return_value=(evidence, {}, {})) as task, patch(
            "orchestration.coordinator.stream_chat", side_effect=InvalidDecision("动作无法识别")
        ), patch("orchestration.coordinator.ask_json", side_effect=DesignError("连接超时")):
            source = {"message": "规模还没定，先做案例和规范调研。",
                      "history": [{"user": "生成平面", "assistant": "医院规模？"}]}
            result = coordinate(None, source, lambda _: None)
        task.assert_called_once()
        self.assertEqual(result["status"], "partial")
        self.assertIn("调研", result["message"])
