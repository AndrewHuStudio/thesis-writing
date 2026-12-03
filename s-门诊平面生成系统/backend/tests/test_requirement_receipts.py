"""Regression checks at the specialist and coordinator handoff boundaries."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agents.requirements.actions import execute_action
from agents.requirements.floor_requirements import process
from domain.inputs import DesignError
from orchestration.coordinator import coordinate_turn
from tests import test_floor_requirements as fixtures


def router(actions):
    words = iter(actions)
    def choose(config, instruction, data, publish, *, reader):
        return reader(iter([next(words) + "\n", "本轮核对结束。"]), publish)
    return patch("orchestration.coordinator.stream_chat", side_effect=choose)


class RequirementReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = fixtures.FloorRequirementsTests()
        fixture.setUpClass()
        fixture.setUp()
        fixture.approved_fixture()
        fixture.act("release")
        cls.approved = fixture.draft

    def test_direct_and_inspected_standards_queries_preserve_release_and_graph(self):
        original = self.approved
        report = deepcopy(original["standards"])
        for actions in [["retrieve_standards", "final"], ["inspect", "retrieve_standards", "final"]]:
            with self.subTest(actions=actions), router(actions), patch(
                    "agents.requirements.actions.retrieve_standards", return_value=report), patch(
                    "agents.requirements.floor_requirements.retrieve_standards", return_value=report):
                source = dict(message="请查阅当前适用条款，只用于比较。", floor=deepcopy(original),
                              topology={"revision": 3, "checksum": "example", "scope": "floor"}, has_topology=True)
                events = []
                _, state = coordinate_turn(None, source, events.append)
                receipt = next(e["result"] for e in events if e.get("event") == "returned"
                               and e.get("action") == "retrieve_standards")
                self.assertNotIn("draft", receipt)
                self.assertEqual(state["floor"], original)
                self.assertEqual(state["topology"], source["topology"])
                self.assertEqual(state["research"]["standards"], report)

    def test_lookup_at_requirements_button_is_read_only(self):
        original = deepcopy(self.approved)
        report = dict(clauses=[], gaps=["资料待核查"])
        with patch("agents.requirements.floor_requirements.retrieve_standards", return_value=report):
            receipt = process(dict(action="retrieve_standards", draft=original))
        self.assertEqual(receipt["standards"], report)
        self.assertNotIn("draft", receipt)
        self.assertEqual(original, self.approved)
        with self.assertRaises(DesignError):
            process(dict(action="confirm_standards", draft=original, standards=report))

    def revise(self, text, model_reply, decision=None):
        state = dict(message=text, floor=deepcopy(self.approved))
        if decision:
            state["answered_decision"] = decision
        with patch("agents.requirements.actions.ask_json", return_value=model_reply) as ask:
            facts, result = execute_action("revise", None, state, lambda _: None)
        return state, facts, result, ask.call_args.args[2]

    def test_selected_space_and_fields_follow_the_decision(self):
        for space_id in ("M01", "M02"):
            answer = dict(request=f"只改 {space_id} 的数量。", question="这个空间调为多少间？", answer="7 间")
            state, _, result, inputs = self.revise("7 间", dict(space_id=space_id, count=7), answer)
            self.assertEqual(inputs["original_request"], answer["request"])
            self.assertEqual(inputs["decision"], answer)
            self.assertEqual(inputs["assignment"]["space_ids"], [space_id])
            self.assertEqual(inputs["assignment"]["fields"], ["count"])
            self.assertTrue(inputs["input_version"])
            self.assertEqual(result["status"], "floor_update")
            changed = [x["id"] for x,y in zip(state["floor"]["spaces"], self.approved["spaces"]) if x != y]
            self.assertEqual(changed, [space_id])

    def test_specialist_cannot_write_unrequested_row_or_field(self):
        for request, proposed in [
                ("只把 M01 的净面积改到 20 平米", dict(space_id="M02", target_net_m2=20)),
                ("M01 面积调到 20 ㎡", dict(space_id="M01", target_net_m2=20, count=34)),
                ("把 M01 的数量改为九间", dict(space_id="M01", count=6)),
                ("把 M01 调为 4 间", dict(space_id="M01", count=4, target_net_m2=88))]:
            with self.subTest(request=request), self.assertRaises(DesignError):
                self.revise(request, proposed)

    def test_unchanged_and_incomplete_are_distinct_from_writes(self):
        space = next(x for x in self.approved["spaces"] if x["id"] == "M01")
        for reply, expected in [(dict(space_id="M01", count=space["count"]), "unchanged"),
                                 (dict(message="还缺明确的处数"), "needs_input")]:
            state, _, result, _ = self.revise(f"M01 设为 {space['count']} 间", reply)
            self.assertEqual(result["status"], expected)
            self.assertNotIn("draft", result)
            self.assertEqual(state["floor"], self.approved)
        same = process(dict(action="revise_space", draft=self.approved, space_id="M01",
                            count=space["count"], target_net_m2=space["target_net_m2"], reason="原值"))
        self.assertEqual(same["draft"], self.approved)

    def test_legacy_and_explicit_reference_first_import_have_distinct_effects(self):
        event = dict(status="floor_draft", draft=deepcopy(self.approved))
        event["draft"]["agent_analysis"] = dict(findings=[{"title": "本附件的解读"}], partial=False)
        for mode in (None, "reference"):
            with self.subTest(mode=mode), patch("agents.requirements.actions.extract_upload", return_value=deepcopy(event)):
                state = dict(upload={"brief": "合成来源"}, message="查阅附件")
                if mode:
                    state["upload_mode"] = mode
                _, receipt = execute_action("extract", None, state, lambda _: None)
                if mode:
                    self.assertNotIn("floor", state)
                    self.assertNotIn("draft", receipt)
                    self.assertEqual(state["analysis"], event["draft"]["agent_analysis"])
                else:
                    self.assertEqual(state["floor"], event["draft"])
                    self.assertTrue(state["brief_source"]["draft_version"])

    def test_same_bytes_preserve_manual_revision_when_upload_is_reattached(self):
        with tempfile.TemporaryDirectory() as tmp:
            renamed = Path(tmp) / "改名后的参考.docx"
            renamed.write_bytes(fixtures.BRIEF.read_bytes())
            state = dict(upload={"path": str(renamed)}, floor=deepcopy(self.approved), message="参考附件，沿用原稿")
            with patch("agents.requirements.actions.extract_upload", side_effect=AssertionError):
                _, receipt = execute_action("extract", None, state, lambda _: None)
        self.assertEqual(state["floor"], self.approved)
        self.assertNotIn("draft", receipt)

    def test_research_reuses_matching_conditions_and_rechecks_changed_or_expired_evidence(self):
        state = dict(message="约500床的门诊入口如何处理")
        report = dict(options=[dict(id="A", name="研究样本", url="https://example.org/sample",
                                   source="project_page")], gaps=[])
        project = dict(hospital_type="综合医院", scale="约500床")
        with patch("agents.requirements.actions.research_scope", return_value=(project, [])), patch(
                "agents.requirements.actions.recommend_cases", return_value=report) as search:
            execute_action("recommend_cases", None, state, lambda _: None)
            project["scale"] = "约五百床"
            state["message"] = "约五百床的门诊入口如何处理？"
            _, receipt = execute_action("recommend_cases", None, state, lambda _: None)
            self.assertTrue(receipt["reused"])
            search.assert_called_once()
            state["research"]["evidence"]["cases"]["state"] = "expired"
            execute_action("recommend_cases", None, state, lambda _: None)
            self.assertEqual(search.call_count, 2)
            project["scale"] = "700床"
            execute_action("recommend_cases", None, state, lambda _: None)
            self.assertEqual(search.call_count, 3)
            state["assignment"] = {"refresh": True}
            execute_action("recommend_cases", None, state, lambda _: None)
            self.assertEqual(search.call_count, 4)
            self.assertEqual(state["research"]["evidence"]["cases"]["sources"], ["https://example.org/sample"])
