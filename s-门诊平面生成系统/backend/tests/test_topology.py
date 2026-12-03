"""Verify the topology handoff and the constraints behind the graph."""

from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from domain.floor_draft import fingerprint
from domain.floor_topology import floor_checks, floor_nodes
from domain.inputs import DesignError, boundary_from, validate_program
from domain.topology_graph import connection, find_path, generation_program
from integrations.resources import read_vocabulary
from orchestration.coordinator import coordinate
from orchestration.topology_request import topology_request
from run import main


PROJECT = Path(__file__).resolve().parents[2]


class TopologyTests(unittest.TestCase):
    def setUp(self):
        self.source = json.loads((PROJECT / "backend/examples/l_shape.json").read_text(encoding="utf-8"))
        self.request = dict(self.source, program_confirmed=True)

    def test_coordinator_routes_start_and_revision(self):
        source = dict(self.request, client_actions=True, topology_graphs=True)
        with patch("orchestration.coordinator.stream_chat", side_effect=AssertionError("explicit action calls no LLM")):
            result = coordinate(None, dict(source, message="进入平面拓扑"), lambda _: None)
            self.assertEqual(result["action"], "start_topology")
            result = coordinate(None, dict(source, has_topology=True, message="修改拓扑：撤销诊室直连"), lambda _: None)
            self.assertEqual(result["action"], "revise_topology")

    def test_gcn_and_ai_have_to_respect_program(self):
        request = deepcopy(self.request)
        request["program"]["optional_connections"].append(["C01", "S01"])
        proposal = {"preferred_pairs": [["R3", "R4"], ["R2", "R4"]], "near_entrance": []}
        with patch("orchestration.topology_request.api_config", return_value=("base", "key", "model")), \
             patch("tools.topology_advice.ai.ask_json", side_effect=[proposal, {"preferred_pairs": []}]):
            graph = topology_request(request, True, lambda _: None)
            revised = topology_request(dict(request, previous=graph, feedback="取消可选直连"), True, lambda _: None)
        self.assertEqual(graph["advice"]["preferred_pairs"], [["P01", "S01"]])
        self.assertTrue(graph["advice"]["rejected"])
        self.assertNotIn(["C01", "S01"], [row["pair"] for row in graph["candidates"]])
        self.assertEqual(revised["revision"], 2)
        self.assertEqual(len(revised["edges"]), 5)
        self.assertNotEqual(graph["checksum"], revised["checksum"])

    def test_confirmed_graph_controls_generation_and_stale_changes_are_rejected(self):
        graph = topology_request(self.request, False, lambda _: None)
        with self.assertRaisesRegex(DesignError, "确认已选"):
            topology_request(dict(self.source, program_confirmed=False), False, lambda _: None)
        program = validate_program(self.source["program"], read_vocabulary()["types"])
        boundary = boundary_from(self.source)
        with self.assertRaisesRegex(DesignError, "请确认当前拓扑"):
            generation_program(boundary, program, graph, None)
        with self.assertRaisesRegex(DesignError, "边界或需求已更改"):
            generation_program(boundary_from(dict(self.source, entrance_edge=1)), program, graph, graph["checksum"])
        tampered = deepcopy(graph)
        tampered["edges"].clear()
        tampered["checksum"] = fingerprint({key: value for key, value in tampered.items() if key != "checksum"})
        with self.assertRaisesRegex(DesignError, "与已确认"):
            generation_program(boundary, program, tampered, tampered["checksum"])
        output = StringIO()
        with patch("sys.stdin", StringIO(json.dumps(dict(self.source, topology=graph, confirmed_topology=graph["checksum"])))), \
             redirect_stdout(output):
            self.assertEqual(main(["run", "--pipe"]), 0)
        result = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(result["report"]["topology"]["checksum"], graph["checksum"])
        physical_doors = {frozenset(door["pair"]) for door in result["report"]["layout"]["doors"]}
        design_doors = {frozenset(edge["pair"]) for edge in graph["edges"] if "@entry" not in edge["pair"]}
        self.assertEqual(physical_doors, design_doors)

    def test_floor_keeps_counts_and_checks_stretcher_exclusion(self):
        packet = json.loads((PROJECT / "contracts/examples/topology-v1.json").read_text(encoding="utf-8"))
        nodes = floor_nodes(packet)
        self.assertEqual(sum(node["kind"] == "room" for node in nodes), sum(row["count"] for row in packet["spaces"]))
        edges = [
            connection("E04.1", "I06.1", "access", "fixture", modes=["stretcher"]),
            connection("I06.1", "I02.1", "access", "fixture", modes=["stretcher"]),
            connection("E04.1", "I02.1", "transfer_window", "fixture", modes=[]),
        ]
        checks = floor_checks(packet, nodes, edges, True)
        direct = next(item for item in checks if item["label"].endswith("推床流线"))
        avoid = next(item for item in checks if item["label"].endswith("流线避让"))
        self.assertEqual(direct["path"], ["E04.1", "I06.1", "I02.1"])
        self.assertEqual(avoid["status"], "failed")
        self.assertEqual(find_path(edges, "E04.1", "I02.1", "stretcher", ["I06.1"]), [])
        corridor = {"id": "@stretcher", "kind": "stretcher_corridor"}
        edges += [connection("E04.1", "@stretcher", "access", "fixture", modes=["stretcher"]),
                  connection("@stretcher", "I02.1", "access", "fixture", modes=["stretcher"])]
        checks = floor_checks(packet, [*nodes, corridor], edges, True)
        avoid = next(item for item in checks if item["label"].endswith("流线避让"))
        self.assertEqual(avoid["path"], ["E04.1", "@stretcher", "I02.1"])

    def test_floor_design_uses_typed_traffic_nodes_and_keeps_review_pending_on_failure(self):
        from tools.design_prompts import FLOOR_TOPOLOGY, topology_prompt

        packet = json.loads((PROJECT / "contracts/examples/topology-v1.json").read_text(encoding="utf-8"))
        proposal = {"circulation": [["@transport", "推床通道", "stretcher_corridor", ""]],
                    "edges": [["E04.1", "@transport", "access", ["stretcher"]],
                              ["@transport", "I02.1", "access", ["stretcher"]]], "note": "推床可经独立通道到 CT"}
        with patch("orchestration.topology_request.api_config", return_value=("base", "key", "model")), \
             patch("agents.floor_topology.ask_json", side_effect=[proposal, DesignError("模型连接中断")]) as ask:
            graph = topology_request({"packet": packet}, True, lambda _: None)
            partial = topology_request({"packet": packet}, True, lambda _: None)
        self.assertEqual([call.args[1] for call in ask.call_args_list], [topology_prompt(FLOOR_TOPOLOGY)] * 2)
        corridor = [node for node in graph["nodes"] if node["kind"] == "stretcher_corridor"]
        self.assertEqual([node["id"] for node in corridor], ["@transport"])
        self.assertEqual(sum("@transport" in edge["pair"] for edge in graph["edges"]), 2)
        avoid = next(item for item in graph["checks"] if item["label"].endswith("流线避让"))
        self.assertEqual(avoid["status"], "passed")
        self.assertEqual(avoid["path"], ["E04.1", "@transport", "I02.1"])
        self.assertEqual(partial["advice"]["source"], "failed")
        self.assertGreater(len(partial["design"]["alternatives"]), 1)
        avoid = next(item for item in partial["checks"] if item["label"].endswith("流线避让"))
        self.assertEqual(avoid["status"], "pending")
