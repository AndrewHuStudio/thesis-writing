"""Verify model-backed design decisions and cross-agent handoffs at their production boundaries."""

from copy import deepcopy
from io import StringIO
from contextlib import redirect_stdout
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from orchestration.coordinator import coordinate, prepare_floor_requirements
from orchestration.topology_request import topology_request
from domain.access_candidates import rank_candidates
from domain.project_context import inventory
from domain.inputs import DesignError
from domain.topology_coordination import requirements_feedback
from tests import test_coordinator as routes
from tests import test_floor_requirements as floor_tests
from run import main


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = json.loads((ROOT / "backend/examples/outpatient_topology.json").read_text(encoding="utf-8"))["input"]
PACKET = json.loads((ROOT / "contracts/examples/topology-v1.json").read_text(encoding="utf-8"))


def turn(**request):
    return topology_request(request, False, lambda _: None)


def scenario():
    return {key: deepcopy(EXAMPLE[key]) for key in ("site", "brief")}


class TopologyCooperationTests(unittest.TestCase):
    def test_real_checkpoint_adds_staff_door_to_central_and_geometry(self):
        data = scenario()
        baseline = turn(input=data, select="central", use_gcn=False)
        design = turn(input=data, select="central")
        self.assertEqual(design["model_status"], "evaluated")
        pair = ["P01","S01"]
        self.assertFalse(any(e["pair"] == pair and e["kind"] == "access" for e in baseline["edges"]))
        selected = next(e for e in design["edges"] if e["pair"] == pair and e["kind"] == "access")
        self.assertEqual(selected["modes"], ["staff"])
        self.assertEqual(selected["model_evidence"]["rank"], 1)
        source = dict(**data["site"], program=data["brief"], topology=design, confirmed_topology=design["checksum"])
        output = StringIO()
        with patch("sys.stdin", StringIO(json.dumps(source))), redirect_stdout(output):
            code = main(["run", "--pipe"])
        result = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(code, 0, result)
        self.assertIn(set(pair), [set(d["pair"]) for d in result["report"]["layout"]["doors"]])
        self.assertEqual(result["report"]["topology"]["access_gcn"]["selected"][0]["pair"], pair)

    def test_real_floor_scores_mapped_instances_with_coverage(self):
        g = turn(packet=PACKET)
        self.assertEqual(g["model_status"], "evaluated")
        evidence = g["model"]["access_gcn"]
        all_ids = {n["id"] for n in PACKET["space_instances"]}
        mapped = set(evidence["types_by_id"])
        self.assertGreater(len(mapped), 12)
        self.assertTrue(all_ids - mapped)
        self.assertEqual(mapped | set(evidence["unmapped_ids"]), all_ids)
        self.assertEqual(len(g["candidates"]), len(mapped)*(len(mapped)-1)//2)
        self.assertTrue(all(set(r["pair"]) <= mapped for r in g["candidates"]))
        self.assertTrue(any(r["nominated"] for r in g["candidates"]))

    def test_high_scores_do_not_override_permissions_or_indistinguishable_rooms(self):
        data = scenario()
        data["brief"]["optional_connections"] = []
        graph = turn(input=data, select="central")
        self.assertEqual(graph["model_status"], "evaluated")
        self.assertFalse(any(e["nominated"] for e in graph["candidates"]))
        rooms = [{"id": "P1", "type": "treatment"}, {"id": "P2", "type": "treatment"},
                 {"id": "S", "type": "staff_support"}]
        scores = [{"pair": ["P1", "S"], "score": .99}, {"pair": ["P2", "S"], "score": .99},
                  {"pair": ["P1", "P2"], "score": 0.}]
        ranked = rank_candidates(scores, rooms, [], [], {})
        self.assertFalse(any(r["nominated"] for r in ranked))

    def test_mixed_request_drafts_inventory_then_applies_quoted_flow_to_new_graph(self):
        focus = "患者与医护流线分开"
        message = f"先编制首层诊室和候诊清单，再画初步拓扑，{focus}。"
        with patch("agents.requirements.floor_composition.ask_json", return_value=routes.FLOOR_PROPOSAL):
            result, contexts, events = routes.CoordinatorTests().run_turn([
                ("propose_floor", "编制草稿。"), ("start_topology " + json.dumps({"focus": focus}), "组织交通。")],
                message=message, case_report=routes.CASE_REPORT, client_actions=True, topology_graphs=True)
        draft = routes.floor_receipt(events)["draft"]
        task = result["topology_task"]
        self.assertEqual((task["focus"], task["request"], result["status"]), (focus, message, "waiting"))
        self.assertIn("start_topology", contexts[-1]["available"])
        self.assertNotIn("confirm_topology", contexts[-1]["available"])
        graph = turn(floor_draft=draft, topology_task=task)
        self.assertEqual(graph["topology_task"], task)
        self.assertIn("separate_flows", graph["input"]["preferences"])
        self.assertGreaterEqual(len({c["signature"] for c in graph["alternatives"]}), 2)
        staff = [e for e in graph["edges"] if "@route/staff" in e["pair"]]
        self.assertTrue(staff)
        self.assertTrue(all(e["modes"] == ["staff"] for e in staff))
        self.assertFalse(any("staff" in e["modes"] for e in graph["edges"] if "@corridor" in e["pair"]))
        no_focus = turn(floor_draft=draft, topology_task=dict(task, focus=""))
        self.assertIn("separate_flows", no_focus["input"]["preferences"])
        self.assertEqual(no_focus["questions"], [])
        self.assertEqual(graph["input"]["brief"]["status"], "draft")
        self.assertIsNone(graph["handoff"])
        direct = coordinate(None, dict(message="进入平面拓扑", floor=draft, topology_graphs=True,
                                       client_actions=True), lambda _: None)
        self.assertEqual(direct["action"], "start_topology")
        with self.assertRaises(DesignError):
            turn(floor_draft=draft, topology_task=dict(task, focus="编造的新要求"))

    def test_formal_amendment_returns_to_requirements_and_expires_on_revision(self):
        fixture = floor_tests.FloorRequirementsTests()
        fixture.draft = floor_tests.new_draft(floor_tests.BRIEF)
        fixture.approved_fixture()
        packet = fixture.act("release")["handoff"]
        graph = turn(packet=packet, feedback="增加二次候诊空间")
        self.assertEqual(graph["status"], "awaiting_input")
        state = dict(topology=graph, floor=fixture.draft, message="请把刚才提的候诊空间加回首层需求表")
        feedback = requirements_feedback(state)
        self.assertEqual(feedback["status"], "awaiting_requirements_review")
        delta, = feedback["changes"]
        self.assertEqual((delta["operation"], delta["after"]["name"]), ("add", "二次候诊空间"))
        self.assertEqual(inventory(state)["topology"]["requirements_feedback"], feedback)
        basis = dict(kind="material", ref="topology_review", reason="依本轮要求落实拓扑修订回执的二次候诊空间。")
        edits = dict(spaces=[dict(id="M99", department="M", name=delta["after"]["name"], count=1,
                                  target_net_m2=12, basis=basis, area_basis=routes.ASSUMPTION)])
        with patch("agents.requirements.floor_composition.ask_json", return_value=edits) as model:
            _, _, events = routes.CoordinatorTests().run_turn([("revise_floor","核对回执。"),("final","已更新。")], **state)
        self.assertEqual(model.call_args.args[2]["materials"]["topology_review"], feedback)
        revised = routes.floor_receipt(events)["draft"]
        self.assertTrue(any(s["id"] == "M99" and s["name"] == "二次候诊空间" for s in revised["spaces"]))
        self.assertNotIn("release", revised["approvals"])
        expired = prepare_floor_requirements("revise_floor", dict(state, floor=revised), [])["topology_review"]
        self.assertEqual((expired["status"], expired["changes"]), ("stale", []))
        renewed = turn(floor_draft=revised, previous=graph)
        self.assertEqual(renewed["parent_checksum"], graph["checksum"])
        self.assertIn("M99", {n["id"] for n in renewed["nodes"]})
        self.assertNotIn("floor_packet", renewed)
        self.assertFalse(renewed["amendments"] or renewed["handoff"])

    def test_release_preserves_user_relation_and_flow_preference_with_new_instance_ids(self):
        fixture = floor_tests.FloorRequirementsTests()
        fixture.draft = floor_tests.new_draft(floor_tests.BRIEF)
        fixture.approved_fixture()
        draft = turn(floor_draft=fixture.draft, feedback="C06 与 C08 靠近，患者与医护流线分开")
        self.assertEqual(draft["constraints"][0]["pair"], ["C06", "C08"])
        packet = fixture.act("release")["handoff"]
        formal = turn(previous=draft, packet=packet)
        self.assertEqual(formal["parent_checksum"], draft["checksum"])
        self.assertEqual(formal["floor_packet"]["checksum"], packet["checksum"])
        self.assertEqual(formal["constraints"][0]["pair"], ["C06.1", "C08.1"])
        self.assertIn("separate_flows", formal["input"]["preferences"])
        self.assertFalse(formal["amendments"] or formal["questions"])
        self.assertEqual(formal["status"], "awaiting_review")
