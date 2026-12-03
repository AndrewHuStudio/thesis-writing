"""Independent designs, missing evidence, incremental revisions and geometry handoff."""

from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from domain.inputs import DesignError
from domain.topology_organization import Network
from orchestration.topology_request import topology_request
from run import main


ROOT = Path(__file__).resolve().parents[2]
CASE = json.loads((ROOT / "backend/examples/outpatient_topology.json").read_text(encoding="utf-8"))["input"]
FIELDS = ["site brief cases", "site brief", "site cases", "brief cases", "site", "brief", "cases", ""]


def turn(req, api=False):
    return topology_request(deepcopy(req), api, lambda event: None)


def initial(fields):
    return turn({"input": {k: CASE[k] for k in fields.split()}, "use_gcn": False})


def concept(**kwargs):
    return turn(dict(input=deepcopy(CASE), **kwargs))


def kind_edges(candidate, kind):
    return {tuple(e["pair"]) for e in candidate["edges"] if e["kind"] == kind}


class TopologyScenarioTests(unittest.TestCase):
    def test_a_through_h(self):
        for letter, fields in zip("ABCDEFGH", FIELDS, strict=True):
            with self.subTest(scenario=letter):
                g = initial(fields)
                self.assertEqual(g["scenario"], letter)
                if "brief" in fields:
                    self.assertEqual(g["status"], "awaiting_review")
                    self.assertGreaterEqual(len(g["alternatives"]), 2)
                    sig = {c["signature"] for c in g["alternatives"]}
                    self.assertEqual(len(sig), len(g["alternatives"]))
                    scores = [c["score"] for c in g["alternatives"]]
                    self.assertEqual(scores, sorted(scores, reverse=True))
                    self.assertTrue({"C01", "P01", "S01", "T01"} <= {n["id"] for n in g["nodes"]})
                    self.assertNotIn(("C01", "S01"), kind_edges(g, "access"))
                else:
                    self.assertEqual(g["status"], "awaiting_input")
                    self.assertTrue(g["questions"])
                    self.assertEqual(g["nodes"], [])
                if "site" in fields:
                    self.assertEqual(g["site_analysis"]["area_m2"], 192)
                    self.assertTrue(g["zoning"])
                else:
                    self.assertFalse(g["site_analysis"])
                if "cases" in fields:
                    self.assertIn(["staff_support", "treatment", "direct"], g["templates"][0]["patterns"])
                    self.assertNotIn("old-1", {n["id"] for n in g["nodes"]})
                elif g["alternatives"]:
                    self.assertIsNone(g["alternatives"][0]["metrics"]["cases"])
                self.assertFalse(g["model"])

    def test_start_dialogue_and_assumed_list(self):
        blank = turn({})
        g = turn(dict(previous=blank, message="社区医院门诊"))
        self.assertEqual(g["status"], "initial_assumption")
        self.assertEqual(len([n for n in g["nodes"] if n["kind"] == "room"]), 3)
        self.assertIsNone(g["handoff"])
        extra = turn(dict(previous=g, feedback="增加二次候诊空间"))
        self.assertTrue(extra["assumptions"])
        self.assertEqual(len([n for n in extra["nodes"] if n["kind"] == "room"]), 4)
        confirmed = turn(dict(previous=g, confirm_assumptions=True))
        self.assertFalse(confirmed["assumptions"])
        self.assertEqual(confirmed["status"], "awaiting_review")

    def test_user_text_counts_and_unknown_feedback(self):
        dozen = turn({"brief": "十二间诊室"})
        self.assertEqual(len([r for r in dozen["nodes"] if r["kind"] == "room"]), 12)
        g = turn({"brief": "2间诊室和1间分诊"})
        ids = {r["id"] for r in g["nodes"]}
        self.assertTrue({"consultation.1", "consultation.2", "triage"} <= ids)
        revised = turn(dict(previous=g, feedback="希望诊室更加集中"))
        self.assertIn(("consultation.1", "consultation.2"), kind_edges(revised, "adjacent"))
        unclear = turn(dict(previous=revised, feedback="我希望病房里所有颜色都不一样"))
        self.assertTrue(unclear["unresolved"])
        self.assertEqual(turn(dict(previous=unclear))["status"], "awaiting_input")
        self.assertEqual(turn(dict(previous=unclear, dismiss_feedback=True))["status"], "awaiting_review")

    def test_standard_and_hard_conflict_exclude_high_scores(self):
        conflict = dict(id="r", pair=["C01", "S01"], relation="direct", priority="hard", source="测试任务书第二条")
        g = turn({"input": {**CASE, "rules": [conflict]}})
        self.assertEqual(g["status"], "blocked")
        self.assertFalse(g["selected"] or g["handoff"])
        for c in g["alternatives"]:
            self.assertIsNone(c["score"])
            self.assertIn("硬约束相互排斥", [check["label"] for check in c["checks"]])
        std = dict(conflict, verified=False, applies_to="测试区")
        g = turn({"input": {**CASE, "standards": [std]}})
        self.assertEqual(g["constraints"][-1]["priority"], "pending")
        self.assertIsNone(g["alternatives"][0]["metrics"]["standards"])
        std["verified"] = True
        self.assertEqual(turn({"input": {**CASE, "standards": [std]}})["status"], "blocked")
        text_clause = dict(id="测试条文", constraint="需按项目条件核验", priority="hard", verified=True)
        pending = turn({"input": {**CASE, "standards": [text_clause]}, "select":"central"})
        self.assertIsNone(pending["handoff"])
        self.assertTrue(any(c["label"] == "测试条文" and c["status"] == "pending" for c in pending["checks"]))

    def test_hard_separation_requires_different_corridors(self):
        r = dict(pair=["C01", "P01"], priority="hard", relation="separate")
        g = turn({"input": {**CASE, "rules": [r]}})
        cs = {c["id"]: c for c in g["alternatives"]}
        self.assertFalse(cs["central"]["eligible"])
        self.assertTrue(cs["grouped"]["eligible"])
        for c in g["alternatives"]:
            if c["eligible"]:
                self.assertTrue(Network(c).satisfies(r["pair"], "separate"))
        with self.assertRaisesRegex(DesignError, "硬约束"):
            turn(dict(previous=g, select="central"))

    def test_routes_and_minimum_area_gate(self):
        v = deepcopy(CASE)
        v["site"]["available_area_m2"] = 15
        self.assertEqual(turn({"input": v})["status"], "blocked")
        v["site"] = {"redline": [[0,0],[1,0],[1,1],[0,0]]}
        g = turn({"input": v})
        self.assertEqual(g["status"], "awaiting_review")
        self.assertNotIn("available_area_m2", g["site_analysis"])
        v["brief"]["patient_route"] = ["@entry", "S01"]
        g = turn({"input": v})
        self.assertEqual(g["status"], "blocked")
        self.assertTrue(any(c["label"] == "指定流线不通 · patient" for c in g["checks"]))

    def test_case_service_and_historical_graph_are_type_templates(self):
        g = turn({"cases": {"selected": ["a"], "options": [
            {"id":"a", "takeaway":"采血与检验相邻。"}, {"id":"b", "title":"未选案例"}]}})
        self.assertEqual([t["id"] for t in g["templates"]], ["a"])
        self.assertIn(["collection", "laboratory", "adjacent"], g["templates"][0]["patterns"])
        h = turn({"history": [concept()]})
        self.assertEqual(h["scenario"], "G")
        self.assertTrue(h["templates"][0]["types"])
        self.assertFalse(h["nodes"])

    def test_site_only_addition_then_cases_and_pair_feedback(self):
        first = initial("brief")
        second = turn(dict(previous=first, input={"site": CASE["site"]}))
        third = turn(dict(previous=second, input={"cases": CASE["cases"]}))
        self.assertEqual([g["scenario"] for g in (first, second, third)], ["F","B","A"])
        self.assertEqual(second["reuse"]["recomputed_pairs"], 0)
        self.assertEqual(third["reuse"]["recomputed_pairs"], 1)
        revised = turn(dict(previous=third, feedback="希望分诊室与处置室靠近"))
        self.assertEqual(revised["reuse"]["recomputed_pairs"], 1)
        self.assertTrue(revised["reuse"]["reused_circulation"])
        self.assertIn(("P01","T01"), kind_edges(revised, "near"))
        self.assertEqual(revised["parent_checksum"], third["checksum"])
        self.assertEqual(first["input"]["brief"], CASE["brief"])
        changed = turn(dict(previous=revised, feedback="希望患者流线与医护流线分离"))
        network = Network(changed)
        corridors = {n["id"] for n in changed["nodes"] if n["kind"].endswith("corridor")}
        self.assertFalse(corridors.intersection(network.neighbors["patient"], network.neighbors["staff"]))

    def test_source_conflicts_resolve_and_local_edit(self):
        g = concept()
        disputed = turn(dict(previous=g, input={"site":{"orientation":"东向"},
                             "provenance":{"site":{"source":"第二来源","confidence":.9}}}))
        self.assertEqual(disputed["status"], "awaiting_input")
        self.assertFalse(disputed["selected"])
        self.assertEqual(disputed["disputes"][0]["field"], "site")
        stable = turn(dict(previous=disputed))
        restored = turn(dict(previous=stable, resolve={"site":"proposed"}))
        self.assertEqual(restored["site_analysis"]["orientation"], "东向")
        self.assertEqual(restored["sources"]["site"]["source"], "第二来源")
        edited = turn(dict(previous=restored, changes=[dict(op="upsert", field="rooms", id="T01",
                                                            value=dict(capacity=20))]))
        self.assertEqual(next(n["capacity"] for n in edited["nodes"] if n["id"]=="T01"), 20)
        with self.assertRaisesRegex(DesignError, "另一版"):
            turn(dict(previous=restored, base_checksum=g["checksum"]))

    def test_unavailable_and_real_gcn_are_distinguished(self):
        with patch("tools.topology_sources.infer_access", side_effect=ImportError("checkpoint unavailable")):
            fallback = concept(use_gcn=True)
        self.assertFalse(fallback["candidates"] or fallback["model"])
        self.assertIn("unavailable", fallback["model_status"])
        self.assertEqual(fallback["status"], "awaiting_review")
        actual = concept(use_gcn=True)
        self.assertEqual(actual["model_status"], "evaluated")
        self.assertEqual(len(actual["model"]["access_gcn"]["sha256"]), 64)
        self.assertEqual(len(actual["candidates"]), 6)
        self.assertNotIn(("C01","S01"), kind_edges(actual, "access"))

    def test_partial_schedule_keeps_unresolved_row_and_repairs_by_id(self):
        g = turn({"brief": {"rooms":[{"type":"consultation"}, {"id":"lab"}]}})
        self.assertEqual(g["status"], "awaiting_input")
        self.assertTrue(g["input"]["brief"]["rooms"][0]["id"].startswith("room-"))
        g = turn(dict(previous=g, changes=[dict(field="rooms", op="upsert", id="lab", value=dict(name="检验"))]))
        self.assertEqual(g["status"], "awaiting_review")
        self.assertIn("lab", {r["id"] for r in g["nodes"]})

    def test_draft_can_start_exploration_before_release(self):
        from tests.test_coordinator import CoordinatorTests
        draft = CoordinatorTests().starting_floor()
        g = turn(dict(floor_draft=draft))
        self.assertTrue(g["alternatives"])
        self.assertEqual(g["input"]["brief"]["status"], "draft")
        self.assertIsNone(g["handoff"])

    def test_empty_optional_sources_and_context(self):
        self.assertEqual(turn({"input":None})["scenario"], "H")
        self.assertEqual(turn({"input":{"site":{"entries":None},"cases":None}})["status"], "awaiting_input")
        self.assertEqual(turn({"context":{"hospital_type":"社区门诊"}})["status"], "initial_assumption")

    def test_no_training_vocabulary_still_returns_central_candidate(self):
        with patch("tools.topology_handoff.read_vocabulary", side_effect=FileNotFoundError("missing vocabulary")):
            g = concept(select="central")
        self.assertEqual(g["status"], "awaiting_review")
        self.assertIsNone(g["handoff"])
        self.assertIn("missing vocabulary", g["handoff_reason"])

    def test_authorized_semantic_proposal_is_soft_and_outage_requests_clarification(self):
        g = concept()
        message = "希望 S01 与 P01 的工作交接更顺畅"
        proposal = dict(pair=["S01", "P01"], relation="adjacent", quote=message)
        from tools.design_prompts import TOPOLOGY_FEEDBACK, topology_prompt

        with patch("orchestration.topology_request.api_config", return_value=("base","key","test-model")), \
                patch("tools.topology_feedback.ask_json", side_effect=[{"proposals":[proposal]}, DesignError("offline")]) as ask:
            proposed = turn(dict(previous=g, feedback=message), True)
            failed = turn(dict(previous=g, feedback=message), True)
        self.assertEqual(ask.call_args.args[1], topology_prompt(TOPOLOGY_FEEDBACK))
        self.assertEqual(ask.call_args.args[2]["feedback"], message)
        self.assertEqual(proposed["interpretation"], "llm_proposal")
        self.assertEqual(proposed["constraints"][-1]["priority"], "soft")
        self.assertTrue(failed["questions"])
        self.assertEqual(failed["status"], "awaiting_input")

    def test_live_generation_requires_current_realizable_selection(self):
        g = concept()
        unsupported = turn(dict(previous=g, select="separated"))
        self.assertIsNone(unsupported["handoff"])
        chosen = turn(dict(previous=g, select="central"))
        req = dict(**CASE["site"], program=CASE["brief"], topology=chosen, confirmed_topology=chosen["checksum"])
        def pipe(source):
            stream = StringIO()
            with redirect_stdout(stream), patch("sys.stdin", StringIO(json.dumps(source))):
                code = main(["run", "--pipe"])
            return code, json.loads(stream.getvalue().splitlines()[-1])
        self.assertEqual(pipe(dict(req, confirmed_topology=g["checksum"]))[0], 1)
        self.assertEqual(pipe(dict(req, entrance_edge=1))[0], 1)
        code, result = pipe(req)
        self.assertEqual(code, 0)
        report = result["report"]
        self.assertEqual(report["topology"]["selected_design"]["checksum"], chosen["checksum"])
        doors = {frozenset(d["pair"]) for d in report["layout"]["doors"]}
        self.assertEqual(doors, {frozenset(e["pair"]) for e in chosen["edges"] if e["kind"]=="access" and "@entry" not in e["pair"]})

    def test_floor_packet_produces_reviewable_offline_routes(self):
        packet = json.loads((ROOT/"contracts/examples/topology-v1.json").read_text(encoding="utf-8"))
        g = turn({"packet":packet})
        self.assertEqual({r["id"] for r in packet["space_instances"]}, {r["id"] for r in g["nodes"] if r["kind"]=="room"})
        self.assertGreater(len(g["alternatives"]), 1)
        route = next(c for c in g["checks"] if c["label"].endswith("流线避让"))
        self.assertEqual(route["status"], "passed")
        self.assertTrue(route["path"])
        self.assertNotIn("I06.1", route["path"])
        self.assertTrue(any(c["status"]=="pending" for c in g["checks"]))
        self.assertIsNone(g["handoff"])
        amended = turn(dict(previous=g, feedback="增加二次候诊空间"))
        self.assertEqual(amended["status"], "awaiting_input")
        self.assertEqual(amended["amendments"][0]["owner"], "requirements")
        self.assertEqual([n["id"] for n in amended["nodes"]], [n["id"] for n in g["nodes"]])

    def test_case_changes_a_door_but_never_overrides_a_prohibition(self):
        before = initial("site brief")
        after = turn(dict(previous=before, input={"cases":CASE["cases"]}))
        design = lambda graph: next(c for c in graph["alternatives"] if c["id"] == "grouped")
        self.assertNotIn(("P01","S01"), kind_edges(design(before), "access"))
        self.assertIn(("P01","S01"), kind_edges(design(after), "access"))
        forbid = dict(pair=["P01","S01"], relation="forbid_direct", priority="hard", source="设计师")
        with patch("tools.topology_sources.infer_access", return_value=[dict(pair=["P01","S01"], score=.9999)]):
            blocked = turn(dict(previous=after, input={"rules":[forbid]}, use_gcn=True))
        self.assertNotIn(("P01","S01"), kind_edges(design(blocked), "access"))
