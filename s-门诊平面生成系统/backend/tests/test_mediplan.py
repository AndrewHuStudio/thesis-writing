"""Verify the same composed graph used by the pipe and Studio."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from orchestration.mediplan import mediplan, execute_turn
from run import main
from tests.test_coordinator import CASE_REPORT, FLOOR_PROPOSAL
from tests.test_design_research import DOMAINS, SEARCH_CONFIG, search_response
from tests import test_floor_requirements


BACKEND = Path(__file__).resolve().parents[1]


def pipe(source):
    output = StringIO()
    with patch("sys.stdin", StringIO(json.dumps(source))), redirect_stdout(output):
        code = main(["mediplan", "--pipe"])
    return code, [json.loads(row) for row in output.getvalue().splitlines()]


class MediPlanTests(unittest.TestCase):
    def test_studio_registers_the_two_professional_subgraphs_under_one_entry(self):
        config = json.loads((BACKEND / "langgraph.json").read_text(encoding="utf-8"))
        self.assertEqual(config["graphs"], {"mediplan": "./orchestration/mediplan.py:mediplan"})
        self.assertEqual({name for name, _ in mediplan.get_subgraphs()}, {"topology", "generation"})
        graph = mediplan.get_graph(xray=True)
        self.assertIn("topology:review", graph.nodes)
        self.assertIn("generation:evaluation", graph.nodes)

    def test_real_pipeline_checks_confirmation_before_running_geometry(self):
        example = json.loads((BACKEND / "examples/outpatient_topology.json").read_text(encoding="utf-8"))["input"]
        source = {**example["site"], "message": "开始生成平面", "program": example["brief"],
                  "program_confirmed": True, "select": "central"}
        code, events = pipe(source)
        result = events[-1]
        self.assertEqual(code, 0, result)
        self.assertEqual(result["status"], "awaiting_confirmation")
        self.assertEqual([row["node"] for row in result["steps"]], ["coordinate", "topology"])
        topology = result["artifacts"]["topology"]
        self.assertEqual(topology["selected"], "central")
        self.assertIsNotNone(topology["handoff"])
        self.assertNotIn("report", {k for k, v in result["artifacts"].items() if v is not None})

        source["topology"] = topology
        code, events = pipe(source)
        self.assertEqual((code, events[-1]["status"]), (0, "awaiting_confirmation"))
        self.assertFalse(any(row.get("stage") == "generation" for row in events))
        source["confirmed_topology"] = topology["checksum"]
        code, events = pipe(source)
        result = events[-1]
        self.assertEqual(code, 0, result.get("receipt"))
        report = result["artifacts"]["report"]
        self.assertIn({"P01", "S01"}, [set(door["pair"]) for door in report["layout"]["doors"]])
        self.assertEqual(report["topology"]["selected_design"]["checksum"], topology["checksum"])
        self.assertIn("evaluation", {row.get("stage") for row in events})
        self.assertEqual([step["node"] for step in result["steps"]], ["coordinate", "generation"])

        source["boundary"] = [[0, 0], [19, 0], [18, 14], [12, 14], [12, 9], [0, 9], [0, 0]]
        code, events = pipe(source)
        self.assertEqual((code, events[-1]["status"]), (1, "failed"))
        self.assertIn("边界或需求已更改", events[-1]["receipt"]["detail"])
        self.assertFalse(any(row.get("stage") == "gcn" for row in events))

    def test_floor_and_case_receipts_reach_the_topology_subgraph(self):
        focus = "患者与医护流线分开"
        message = f"综合门诊日门诊量约1000人次。请查案例，拟首层空间清单并推演拓扑，{focus}。"
        decisions = iter([("recommend_cases", "查案例。"), ("propose_floor", "拟清单。"),
                          ("start_topology " + json.dumps({"focus": focus}), "组织交通。")])

        def model(config, prompt, data, publish, *, reader):
            action, text = next(decisions)
            return reader(iter([action + "\n", text]), publish)

        source = dict(message=message, boundary=[[0, 0], [34.43, 0], [34.43, 30.17], [0, 30.17], [0, 0]])
        url = "https://www.archdaily.com/zh/123456/verified-project"
        verified_case = {k: v for k, v in CASE_REPORT["options"][0].items() if k != "id"}
        verified_case.update(url=url, source="project_page")
        with patch("orchestration.mediplan.api_config", return_value=None), patch(
                "orchestration.coordinator.stream_chat", side_effect=model), patch(
                "agents.requirements.actions.research_scope", return_value=({}, [])), patch(
                "agents.requirements.actions.case_search_queries", return_value=["门诊首层"]), patch(
                "tools.floor_cases.search_config", return_value=SEARCH_CONFIG), patch(
                "integrations.web_search.build_opener") as transport, patch(
                "tools.floor_cases.read_case", return_value=verified_case) as read_page, patch(
                "agents.requirements.floor_composition.ask_json", return_value=FLOOR_PROPOSAL):
            transport.return_value.open.side_effect = lambda *args, **kwargs: search_response(Pages=[json.dumps({"url": url})])
            result = execute_turn(source, True, lambda _: None)
        requests = [call.args[0] for call in transport.return_value.open.call_args_list]
        self.assertCountEqual([json.loads(request.data)["Site"] for request in requests], DOMAINS)
        self.assertTrue(all(request.get_header("X-tc-action") == "SearchPro" for request in requests))
        read_page.assert_called_once_with(url)
        self.assertEqual([row["node"] for row in result["steps"]],
                         ["recommend_cases", "propose_floor", "coordinate", "topology"])
        draft, graph = (result["artifacts"][key] for key in ("floor", "topology"))
        self.assertEqual(draft["cases"]["options"][0]["id"], "case-1")
        self.assertEqual(draft["cases"]["options"][0]["url"], url)
        self.assertEqual(graph["topology_task"]["focus"], focus)
        self.assertIn("separate_flows", graph["input"]["preferences"])
        self.assertIsNone(graph["handoff"], "整层探索草稿须保持待确认")

    def test_studio_step_shows_missing_search_key_without_outbound_search(self):
        decisions = iter(("recommend_cases\n我查一下案例。", "final\n请补齐配置。"))

        def model(config, prompt, data, publish, *, reader):
            return reader(iter([next(decisions)]), publish)

        with patch("orchestration.mediplan.api_config", return_value=None), patch(
                "orchestration.coordinator.stream_chat", side_effect=model), patch(
                "agents.requirements.actions.research_scope", return_value=({}, [])), patch(
                "agents.requirements.actions.case_search_queries", return_value=["门诊首层"]), patch(
                "integrations.web_search.local_settings", return_value=("test-id", "")), patch(
                "integrations.web_search.build_opener") as transport:
            result = execute_turn({"message": "搜索门诊案例。"}, True, lambda _: None)
        transport.assert_not_called()
        search = result["steps"][0]
        self.assertEqual(search["node"], "recommend_cases")
        self.assertIn("TENCENTCLOUD_SECRET_KEY", search["summary"])
        self.assertNotIn("test-id", search["summary"])

    def test_formal_floor_topology_returns_the_released_draft(self):
        fixture = test_floor_requirements.FloorRequirementsTests()
        fixture.setUpClass()
        fixture.setUp()
        fixture.approved_fixture()
        result = execute_turn({"message": "我确认当前首层配置并正式交接", "floor": fixture.draft}, False, lambda _: None)
        graph, floor = (result["artifacts"][key] for key in ("topology", "floor"))
        self.assertEqual(result["coordination"]["action"], "confirm_topology")
        self.assertEqual(graph["floor_packet"]["revision"], floor["approvals"]["release"])
        self.assertIsNone(graph["handoff"], "整层图谱不能交给单区出图")
