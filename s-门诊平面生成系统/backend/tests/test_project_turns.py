"""Resumed sessions at Rhino's coordinate entry point."""

from copy import deepcopy
import unittest
import json
from http.client import RemoteDisconnected
from io import BytesIO
from unittest.mock import patch

from domain.inputs import DesignError
from orchestration.coordinator import coordinate
from tests import test_coordinator as fixtures
from tools.design_prompts import DESIGN_BASIS, EVALUATION_RECEIPT, GENERATION_RECEIPT, TOPOLOGY_RECEIPT


def run(source, decide, events, config=None, *, prompts=None):
    def model(config, instructions, data, publish, *, reader):
        if prompts is not None:
            prompts.append(instructions)
        return reader(iter([decide(data) + "\n", "按当前资料核对。"]), publish)

    with patch("orchestration.coordinator.stream_chat", side_effect=model):
        return coordinate(config, source, events.append)


class ProjectTurns(unittest.TestCase):
    def test_saved_footprint_and_routes_without_new_selection(self):
        floor = fixtures.CoordinatorTests().starting_floor()
        source = dict(message="只核对面积和患者去向。", floor=floor)
        before = deepcopy(source)
        events = []

        def decide(data):
            observations = data["observations"]
            if not observations:
                self.assertIn("measure", data["available"])
                return "measure"
            if len(observations) == 1:
                self.assertEqual(observations[0]["result"]["area_m2"], 264)
                return "inspect"
            self.assertEqual(observations[-1]["result"]["route_tasks"], floor["route_tasks"])
            self.assertEqual(observations[-1]["result"]["cases"], floor["cases"])
            return "final"

        self.assertEqual(run(source, decide, events)["status"], "completed")
        self.assertEqual(source, before)
        self.assertFalse(any(e.get("result") for e in events))

    def test_failed_revision_can_still_measure_existing_floor(self):
        floor = fixtures.CoordinatorTests().starting_floor()
        events = []

        def decide(data):
            if not data["observations"]:
                return "revise_floor"
            if len(data["observations"]) == 1:
                self.assertIn("远端断开", data["observations"][0]["result"]["error"])
                self.assertIn("measure", data["available"])
                self.assertNotIn("revise_floor", data["available"])
                return "measure"
            return "final"

        with patch("agents.requirements.floor_composition.ask_json", side_effect=DesignError("远端断开")) as draft:
            result = run(dict(message="修改失败也请核对原稿面积", floor=floor), decide, events)
        draft.assert_called_once()
        self.assertEqual(result["status"], "partial")
        self.assertEqual([e["action"] for e in events if e.get("event") == "returned"], ["measure"])

    def test_read_only_graph_and_selected_scheme(self):
        graph = dict(revision=2, checksum="current", selected="central", nodes=[{"id":"R1","name":"候诊"}],
                     edges=[{"pair":["@entry","R1"],"kind":"access","modes":["patient"]}], checks=[])
        source = dict(message="用已有资料看入口到候诊，只分析", topology=graph, has_topology=True,
                      confirmed_topology="current", report=dict(status="completed",
                      evaluation=dict(patient_route={"length_m":99})), selected_scheme=dict(id="scheme-2", layout={"rooms":{"R1":[]}},
                      evaluation=dict(patient_route=dict(status="reachable", endpoints=["@entry","R1"], length_m=9))))
        before = deepcopy(source)

        def decide(data):
            if not data["observations"]:
                self.assertIn("inspect", data["available"])
                return "inspect"
            facts = data["observations"][0]["result"]
            self.assertEqual(facts["topology"]["edges"], graph["edges"])
            self.assertEqual(facts["topology"]["revision"], 2)
            self.assertTrue(facts["topology"]["confirmed"])
            self.assertEqual(facts["plan"]["evaluation"]["patient_route"]["length_m"], 9)
            return "final"

        events, prompts = [], []
        self.assertEqual(run(source, decide, events, prompts=prompts)["action"], "final")
        self.assertNotIn(EVALUATION_RECEIPT, prompts[0])
        self.assertIn(EVALUATION_RECEIPT, prompts[1])
        self.assertNotIn(GENERATION_RECEIPT, prompts[1])
        self.assertEqual(source, before)
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["inspect"])

    def test_inspect_then_only_search_for_missing_evidence(self):
        from agents.requirements import design_research
        from domain.floor_draft import refresh

        for enough in (True, False):
            floor = fixtures.CoordinatorTests().starting_floor()
            floor["departments"][0]["net_m2"] = 96
            refresh(floor)
            if not enough:
                floor["cases"]["options"].clear()
            source = dict(message="先核对面积差额影响哪些功能，有必要再补查案例", floor=floor)
            before = deepcopy(source)
            events = []
            gap = "候诊和诊室的面积分配"

            def decide(data):
                if not data["observations"]:
                    return "inspect"
                evidence = data["observations"][0]["result"]
                self.assertEqual(evidence["area_account"]["scheduled_net_m2"], 104)
                affected = evidence["area_account"]["departments"][0]
                self.assertEqual((affected["department"], affected["difference_m2"]), ("M", 8))
                self.assertEqual({r["id"] for r in evidence["spaces"] if r["department"] == "M"}, {"M01","M02","M03"})
                if not evidence["cases"]["options"] and len(data["observations"]) == 1:
                    return 'recommend_cases {"focus":"候诊和诊室的面积分配"}'
                return "final"

            with self.subTest(enough=enough), patch.object(design_research, "ask_json",
                    return_value={"queries": ["门诊 候诊 诊室 面积分配"]}) as query, patch(
                    "agents.requirements.actions.recommend_cases", return_value=fixtures.CASE_REPORT) as lookup:
                self.assertEqual(run(source, decide, events, object())["status"], "completed")
                self.assertEqual(source, before)
                if enough:
                    lookup.assert_not_called()
                    query.assert_not_called()
                else:
                    self.assertEqual(query.call_args.args[2]["evidence_gap"], gap)
                    self.assertEqual(lookup.call_args.kwargs["queries"], ("门诊 候诊 诊室 面积分配",))
                    self.assertFalse(any((e.get("result") or {}).get("draft") for e in events))

    def test_saved_route_references_survive_a_specialist_edit(self):
        from agents.requirements.brief_analysis import candidate_paths

        steps = [dict(activity="就诊", candidate_space_ids=["M02"], site_entry_ids=["E1"]),
                 dict(activity="复诊", candidate_space_ids=["M02"], same_instance_as="s1")]
        path = [dict(name="复诊", steps=steps)]
        result = candidate_paths(path, {"M02"}, {"E1"})[0]["steps"]
        self.assertEqual(result, [step | {"stage_id": f"s{i}"} for i, step in enumerate(steps, 1)])
        with self.assertRaises(DesignError):
            candidate_paths(path, {"M01"}, {"E1"})

    def test_scoped_move_updates_routes_and_expires_only_dependent_results(self):
        floor = fixtures.CoordinatorTests().starting_floor()
        floor["spaces"][2]["name"] = "药房"
        before = deepcopy(floor)
        source = dict(message="把药房移到二层，核对首层面积和患者去向，其他功能保留", floor=floor,
                      has_topology=True, topology={"checksum":"previous"}, report={"status":"completed"})
        basis = dict(kind="user", ref="message", reason="按要求将取药服务调整到二层。")
        route = dict(name="普通门诊", instructions="就诊后转二层取药，垂直交通待核实。", basis=basis,
                     paths=[dict(name="就诊取药", steps=[dict(activity="就诊", space_ids=["M02"]),
                                                     dict(activity="上二层取药")])])
        edits = dict(remove_spaces=[dict(id="M03", basis=basis)], routes=[route])
        too_wide = dict(edits, spaces=[dict(id="M02", count=2, basis=basis)])
        events = []

        def decide(data):
            actions = [o["action"] for o in data["observations"]]
            if not actions:
                return "inspect"
            if actions == ["inspect"]:
                return 'revise_floor {"space_ids":["M03"],"routes":["普通门诊"]}'
            self.assertNotIn("current_topology", data)
            if actions[-1] == "revise_floor":
                facts = data["observations"][-1]["result"]
                self.assertEqual(set(facts["invalidated"]), {"topology","report"})
                self.assertEqual(facts["revised_routes"][0]["instructions"], route["instructions"])
                return "inspect"
            self.assertEqual(data["observations"][-1]["result"]["area_account"]["scheduled_net_m2"], 96)
            return "final"

        with patch("agents.requirements.floor_composition.ask_json", side_effect=[too_wide, edits]) as specialist:
            self.assertEqual(run(source, decide, events)["status"], "completed")
        self.assertIn("超出本次局部修改范围", specialist.call_args.args[2]["validation_feedback"])
        saved = [e["result"]["draft"] for e in events if (e.get("result") or {}).get("draft")]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["spaces"], before["spaces"][:2])
        for field in ("site", "cases", "standards"):
            self.assertEqual(saved[0][field], before[field])
        self.assertEqual(floor, before)

    def test_partial_research_only_retries_missing_part_in_same_context(self):
        from agents.requirements.design_research import design_research

        cases = fixtures.CASE_REPORT
        state = dict(assignment={"resume":True}, research=dict(partial=True, cases=cases,
                     context={"project":{}, "topics":[]}))
        with patch("agents.requirements.design_research.recommend_cases") as search, patch(
                "agents.requirements.design_research.retrieve_standards", return_value={"clauses":[], "gaps":["待核对"]}) as standards, patch(
                "agents.requirements.design_research.ask_json", return_value=dict(case_id="case-1", interpretation="已有入口做法", design_question="入口位置？")):
            facts, _ = design_research(None, state, lambda _:None)
        search.assert_not_called()
        standards.assert_called_once()
        self.assertEqual(facts["cases"], cases)

    def test_external_floor_service_and_unresolved_outline(self):
        floor = fixtures.CoordinatorTests().starting_floor()
        floor["design_notes"].append(dict(text="药房已设在二层。", source="任务书"))
        floor["site"]["pending_footprint_m"] = [[0,0],[30,0],[30,10],[0,0]]
        source = dict(message="看看药房原来在哪层", floor=floor)

        def decide(data):
            self.assertNotIn("measure", data["available"])
            if not data["observations"]:
                return "inspect"
            self.assertIn("药房已设在二层。", [row["text"] for row in data["observations"][0]["result"]["design_notes"]])
            return "final"

        events = []
        self.assertEqual(run(source, decide, events)["status"], "completed")
        self.assertEqual([e["action"] for e in events if e.get("event") == "call"], ["inspect"])

    def test_drafting_disconnect_then_summary_failure_publishes_one_accepted_decision(self):
        from integrations.chat_stream import IncompleteModelReply
        from orchestration.human_decision import create_decision

        pending = create_decision(dict(fixtures.DECISION, blocked_action="propose_floor"), "等我选完再编首层")
        model_response = dict(choices=[dict(finish_reason="stop", message=dict(content=json.dumps(fixtures.FLOOR_PROPOSAL)))])
        events = []

        def model(config, instructions, data, publish, *, reader):
            if data["observations"]:
                raise IncompleteModelReply("收尾中断")
            return reader(iter(["propose_floor\n", "按决定拟稿。"]), publish)

        with patch("integrations.ai.build_opener") as opener, patch(
                "orchestration.coordinator.stream_chat", side_effect=model), patch(
                "orchestration.coordinator.ask_json", side_effect=DesignError("收尾仍不可用")):
            opener.return_value.open.side_effect = [RemoteDisconnected(), BytesIO(json.dumps(model_response).encode())]
            result = coordinate(("https://api.example.com", "test", "test"), dict(case_report=fixtures.CASE_REPORT,
                decision_cards=True, boundary=fixtures.RING, pending_decision=pending,
                decision_answer=dict(id=pending["id"], option_id="1")), events.append)
        self.assertEqual(opener.return_value.open.call_count, 2)
        saved = [e for e in events if (e.get("result") or {}).get("draft")]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["decision_acknowledged"], pending["id"])
        self.assertEqual(result["decision_acknowledged"], pending["id"])
        self.assertEqual(result["status"], "partial")

    def test_failed_generation_reports_current_missing_door_with_previous_preview(self):
        old = dict(status="completed", layout={"rooms":{"M01":[]}},
                   evaluation=dict(patient_route=dict(status="reachable", length_m=9)))
        issue = dict(code="missing_connection", pair=["M01", "M02"])
        receipt = dict(action="generate_plan", status="未完成", detail="已保留前一版预览。",
                       attempts=[dict(attempt=1, passed=False, issues=[issue])])
        def decide(data):
            self.assertEqual(data["review"]["feedback"], [dict(issue, owner="generation")])
            self.assertEqual(data["review"]["geometry_review"], "pending")
            self.assertNotIn("patient_route", data["review"]["evaluation"])
            self.assertNotIn("generate_plan", data["available"])
            return "final"
        source = dict(message="核对这次为什么没有出图", design_result=receipt, report=deepcopy(old))
        prompts = []
        result = run(source, decide, [], prompts=prompts)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(source["report"], old)
        self.assertIn(GENERATION_RECEIPT, prompts[0])
        self.assertIn(EVALUATION_RECEIPT, prompts[0])
        self.assertNotIn(TOPOLOGY_RECEIPT, prompts[0])

    def test_topology_receipt_keeps_new_graph_pending_architect_review(self):
        receipt = dict(action="start_topology", status="待确认拓扑", detail="已返回组团图谱。")
        graph = dict(revision=2, selected="cluster", scope="zone", checksum="new", status="awaiting_review")
        source = dict(message="按清单组织空间", design_result=receipt, topology=graph, confirmed_topology="old")
        prompts = []

        def decide(data):
            self.assertEqual(data["design_result"], receipt)
            self.assertEqual(data["current_topology"]["revision"], 2)
            self.assertFalse(data["current_topology"]["confirmed"])
            self.assertNotIn("generate_plan", data["available"])
            return "final"

        self.assertEqual(run(source, decide, [], prompts=prompts)["action"], "final")
        self.assertIn(DESIGN_BASIS, prompts[0])
        self.assertIn(TOPOLOGY_RECEIPT, prompts[0])
        self.assertNotIn(GENERATION_RECEIPT, prompts[0])

    def test_designer_handoff_returns_actual_review_and_cannot_repeat_generation(self):
        floor_result = dict(action="generate_plan", status="已完成", detail="")
        source = dict(message="采用这版并核对患者路线", design_result=floor_result, client_actions=True,
                      program_confirmed=True, program={"rooms":[]}, boundary=fixtures.RING,
                      report=dict(status="completed", layout={"rooms":{"R1":[]}}, evaluation={
                          "patient_route":{"status":"reachable", "endpoints":["@entry","R1"], "length_m":9}}))
        def decide(data):
            self.assertEqual(data["design_result"], floor_result)
            self.assertEqual(data["review"]["evaluation"]["patient_route"]["length_m"], 9)
            self.assertFalse(set(data["available"]) & {"generate_plan","start_topology","revise_topology","propose"})
            return "final"
        events = []
        self.assertEqual(run(source, decide, events)["status"], "completed")
        self.assertFalse(any(e.get("event") == "call" for e in events))


if __name__ == "__main__":
    # Prepare the two local inputs consumed by ResumedFloorSmoke in a disposable directory.
    import argparse
    from pathlib import Path
    from domain.floor_draft import refresh
    from tests.test_floor_requirements import FloorRequirementsTests

    parser = argparse.ArgumentParser()
    parser.add_argument("--rhino-fixtures", required=True, type=Path)
    output = parser.parse_args().rhino_fixtures
    output.mkdir(parents=True, exist_ok=True)
    draft = fixtures.CoordinatorTests().starting_floor()
    draft["spaces"][2]["name"] = "药房"
    route = draft["route_tasks"][0]
    route["instructions"] = "候诊、就诊、取药。"
    route["paths"][0]["steps"].append(dict(stage_id="s3", activity="首层取药", candidate_space_ids=["M03"]))
    approved = FloorRequirementsTests()
    approved.setUpClass()
    approved.setUp()
    approved.approved_fixture()
    for name, data in (("floor", refresh(draft)), ("approved", approved.draft)):
        with (output / (name + ".json")).open("x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False)
