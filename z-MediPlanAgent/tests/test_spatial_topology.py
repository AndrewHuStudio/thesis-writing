"""Exercise topology through the application graph and the shared Store."""

from copy import deepcopy
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langsmith import tracing_context

from core.artifacts import read_artifact, validate_value
from core.store import StaleState, Store
from core.tools import ToolError
from mediplan import graph_config, mediplan
from test_requirements import example_brief
from test_runtime import ScriptedModel, call, finish, reply
from tools.design_brief import BRIEF_KEY
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.spatial_topology import SCHEMA_VERSION, SPATIAL_TOPOLOGY, TOPOLOGY_KEY
from tools.topology_gcn import TOOL_NAME, predict_access, screen_separation
from tools.topology_semantics import READ_TAXONOMY


def example_topology():
    exam = {"id": "exam", "name": "普通诊室", "group_id": "clinical", "room_id": "exam", "quantity": 20,
            "semantics": {"type": "consultation", "level": "room", "known": "confirmed",
                          "scope": "outpatient", "functional_zone": "Z02"}, "basis_ids": ["decision"]}
    wait = exam | {"id": "wait", "name": "候诊区", "room_id": "wait", "quantity": None,
                   "semantics": exam["semantics"] | {"type": "hall", "level": "open_space"}}
    hall = exam | {"id": "hallway", "name": "入口走廊", "room_id": None, "quantity": 1,
                   "semantics": exam["semantics"] | {"type": "corridor", "level": "unknown"}}
    return {
        "summary": "诊疗组经候诊与入口走廊联系",
        "nodes": [exam, wait, hall],
        "groups": [{"id": "clinical", "name": "诊疗组", "basis_ids": ["decision"]}],
        "relations": [
            {"id": "r1", "from_id": "exam", "to_id": "wait", "kind": "access", "via_ids": [],
             "basis_ids": ["brief-link"]},
            {"id": "r2", "from_id": "wait", "to_id": "hallway", "kind": "access", "via_ids": [],
             "basis_ids": ["decision"]},
            {"id": "r3", "from_id": "hallway", "to_id": "exam", "kind": "via", "via_ids": ["wait"],
             "basis_ids": ["decision"]},
        ],
        "circulation": [{"id": "patients", "kind": "patient", "route": ["hallway", "wait", "exam"],
                         "description": "从入口经候诊进入诊室", "basis_ids": ["decision"]}],
        "constraints": [{"id": "c1", "kind": "access", "priority": "hard", "entity_ids": ["exam", "wait"],
                         "description": "诊室对科内候诊直接通行", "applies_when": "门诊接诊时段",
                         "basis_ids": ["brief-condition"]}],
        "basis": [{"id": "decision", "kind": "design_judgment", "reference": None, "statement": "候诊靠近诊察"},
                  {"id": "brief-condition", "kind": "brief_requirement", "reference": "req1",
                   "statement": "业主确认直接通行"},
                  {"id": "brief-link", "kind": "brief_relationship", "reference": "wait:exam:direct_access",
                   "statement": "任务书明确候诊至诊室的直接通行"}],
        "open_questions": ["待核实走廊布置"],
    }


def publication(expected, brief, patch):
    return reply(call(PUBLISH_TOPOLOGY.name, {"expected_revision": expected, "brief_revision": brief, "patch": patch}))


def delegate(operation):
    return reply(call("delegate", {"agent": "topology", "assignment": "根据正式任务书组织拓扑",
                                   "task_scope": {"operation": operation}}))


class TopologyTests(unittest.TestCase):
    def test_medigraph_assets_belong_to_this_checkout(self):
        from tools.topology_gcn import MODEL_DIR, FROZEN_RUN
        from tools.topology_semantics import TAXONOMY_PATH

        expected = Path(__file__).resolve().parents[2] / "m-MediGraph"
        self.assertEqual(MODEL_DIR, expected)
        self.assertEqual(TAXONOMY_PATH, expected / "datasets/taxonomy.json")
        self.assertEqual(FROZEN_RUN, expected / "experiments/phase09-independent/frozen/20261207")
        self.assertTrue((MODEL_DIR / "training/predict_access.py").is_file())
        self.assertIn("functional_zone", READ_TAXONOMY.run({})["fields"])
        for model in ("Frequency", "MLP", "GCN"):
            self.assertGreater((FROZEN_RUN / f"{model}.pt").stat().st_size, 256)

    def test_prediction_overrides_keep_gcn_specific_scope(self):
        from tools.medigraph import FROZEN_RUN, prediction_python, prediction_run

        with patch.dict("os.environ", {"MEDIPLAN_GCN_PYTHON": "legacy.exe", "MEDIPLAN_GCN_RUN": "legacy"},
                        clear=True):
            self.assertEqual(prediction_python(), Path("legacy.exe").resolve())
            self.assertEqual(prediction_run("GCN"), Path("legacy"))
            self.assertEqual(prediction_run("MLP"), FROZEN_RUN)
            with patch.dict("os.environ", {"MEDIPLAN_PREDICTION_PYTHON": "current.exe",
                                           "MEDIPLAN_PREDICTION_RUN": "current"}):
                self.assertEqual(prediction_python(), Path("current.exe").resolve())
                self.assertEqual(prediction_run("GCN"), Path("current"))
                self.assertEqual(prediction_run("Frequency", FROZEN_RUN), FROZEN_RUN)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "project.sqlite3")
        self.brief = example_brief()
        self.brief["relationships"][0].update(relation="direct_access", status="user_confirmed")
        self.brief["requirements"].append({"id": "req1", "kind": "access", "entity_ids": ["exam", "wait"],
                                          "priority": "required", "description": "直接通行",
                                          "status": "user_confirmed", "basis": "用户确认"})

    def run_graph(self, responses, task_type, scope):
        model = ScriptedModel(*responses)
        config = graph_config(str(uuid4()))
        with tracing_context(enabled=False):
            graph = mediplan(model, self.store, checkpointer=InMemorySaver())
            events = list(graph.stream({"goal": "做空间拓扑", "task_type": task_type, "task_scope": scope},
                                       config, stream_mode="custom", subgraphs=True, version="v1"))
            return graph.get_state(config).values, [event for _, event in events]

    def publish(self, expected, source, patch, operation=None):
        args = {"expected_revision": expected, "brief_revision": source, "patch": patch}
        return self.store.publish(
            operation or str(uuid4()), key=TOPOLOGY_KEY, expected_revision=expected, request=args,
            produce=partial(PUBLISH_TOPOLOGY.run, args),
            validate=partial(validate_value, TOPOLOGY_KEY, SPATIAL_TOPOLOGY),
            dependencies=SPATIAL_TOPOLOGY.dependencies,
        )

    def test_graph_requires_topology_publication_and_blocks_other_writers(self):
        self.store.seed({BRIEF_KEY: self.brief})
        patch = example_topology()
        state, events = self.run_graph([
            publication(0, 1, patch), delegate("design"), finish(),
            reply(call("publish_design_brief", {"expected_revision": 1, "draft_revision": 1})),
            reply(call("read_state", {"keys": [BRIEF_KEY, TOPOLOGY_KEY]})),
            reply(call("read_artifact", {"key": BRIEF_KEY, "revision": 1, "path": ["rooms"]})),
            reply(call(READ_TAXONOMY.name, {"fields": ["type"]})),
            publication(0, 1, patch), finish(), finish(),
        ], "topology", {"operation": "design"})
        self.assertEqual(state["status"], "completed")
        self.assertEqual(state["completion_result"]["artifact"], {"key": TOPOLOGY_KEY, "revision": 1})
        self.assertEqual(state["completion_result"]["brief"], {"key": BRIEF_KEY, "revision": 1})
        self.assertEqual(state["completion_result"]["instance_count"], 21)
        self.assertEqual(state["completion_result"]["unresolved_node_count"], 1)
        self.assertEqual(state["completion_result"]["concept_topology"], "completed")
        self.assertEqual(state["completion_result"]["geometry_readiness"], "blocked")
        self.assertIn("unresolved_quantities", state["completion_result"]["geometry_blocker_codes"])
        self.assertEqual(state["completion_result"]["geometry_review"], "not_reviewed")
        self.assertEqual([e["receipt"]["error"]["code"] for e in events
                          if e["kind"] == "tool_result" and not e["receipt"]["ok"]],
                         ["permission_denied", "completion_unverified", "permission_denied"])
        self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 1)[2], [{"key": BRIEF_KEY, "revision": 1}])

    def instance_handoff_fixture(self):
        patch = example_topology()
        for room, node, count in zip(self.brief["rooms"], patch["nodes"], (3, 2)):
            room["count"] = {"value": count, "status": "user_confirmed", "basis": "交接验收"}
            node["quantity"] = count
        patch["nodes"][2]["semantics"] = patch["nodes"][2]["semantics"] | {"type": "entrance"}
        self.store.seed({BRIEF_KEY: self.brief})
        entrance = "topology:hallway:1"
        wait_1, wait_2 = "brief:wait:1", "brief:wait:2"
        exam_1, exam_2, exam_3 = (f"brief:exam:{number}" for number in (1, 2, 3))
        pairs = [(entrance, wait_1), (entrance, wait_2), (wait_1, exam_1), (wait_1, exam_2), (wait_2, exam_3)]
        plan = {"relations": [{"from_id": start, "to_id": end, "kind": "access"} for start, end in pairs],
                "circulation": [{"flow_id": "patients", "route": [entrance, wait_1, exam_1]},
                                {"flow_id": "patients", "route": [entrance, wait_1, exam_2]},
                                {"flow_id": "patients", "route": [entrance, wait_2, exam_3]}],
                "via": [{"relation_id": "r3", "route": [entrance, wait_1, exam_1]}],
                "blocking_questions": []}
        return patch, plan

    def test_layout_handoff_requires_explicit_instance_connections(self):
        patch, plan = self.instance_handoff_fixture()
        partial_plan = plan | {"relations": plan["relations"][:-1], "via": [], "circulation": plan["circulation"][:-1]}
        state, _ = self.run_graph([delegate("design"), publication(0, 1, patch | {"instance_plan": partial_plan}),
                                   finish(), finish()], "topology", {"operation": "design"})
        self.assertEqual(state["status"], "completed")
        self.assertEqual(state["completion_result"]["geometry_readiness"], "blocked")
        before = self.store.read_revision(TOPOLOGY_KEY, 1)[0]
        self.assertEqual(before["instance_connectivity"]["unreachable_node_ids"], ["brief:exam:3"])
        self.assertIn("unmet_confirmed_direct_access", state["completion_result"]["geometry_blocker_codes"])
        self.assertIn("unrealized_via", state["completion_result"]["geometry_blocker_codes"])
        self.assertIn("incomplete_circulation_coverage", state["completion_result"]["geometry_blocker_codes"])

        state, _ = self.run_graph([delegate("revise"), publication(1, 1, {"instance_plan": plan}), finish(),
                                   reply(call("read_artifact", {"key": TOPOLOGY_KEY, "revision": 2,
                                                                "path": ["instance_plan", "relations"]})), finish()],
                                  "topology", {"operation": "revise", "require_geometry_ready": True})
        self.assertEqual(state["completion_result"]["geometry_readiness"], "ready")
        self.assertEqual(state["completion_result"]["geometry_review"], "not_reviewed")
        after = self.store.read_revision(TOPOLOGY_KEY, 2)[0]
        self.assertEqual(after["instances"], before["instances"])
        self.assertEqual(after["instance_connectivity"]["unreachable_node_ids"], [])
        self.assertEqual(after["instance_plan"], plan)
        self.assertEqual(after["schema_version"], SCHEMA_VERSION)
        layout_input = next(row["receipt"]["data"] for row in state["evidence"] if row["tool"] == "read_artifact")
        self.assertEqual([row["value"] for row in layout_input["items"]], plan["relations"])

        self.publish(2, 1, {"open_questions": ["核实走廊宽度"]})
        refreshed = self.store.read_revision(TOPOLOGY_KEY, 3)[0]
        self.assertIsNone(refreshed["instance_plan"])
        self.assertEqual(refreshed["geometry_readiness"]["status"], "blocked")
        self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 2)[0]["instance_plan"], plan)

    def test_geometry_required_task_rejects_concept_only_completion(self):
        patch, _ = self.instance_handoff_fixture()
        state, events = self.run_graph([delegate("design"), publication(0, 1, patch), finish(),
                                        finish(), finish("blocked")], "topology",
                                       {"operation": "design", "require_geometry_ready": True})
        self.assertEqual(state["status"], "blocked")
        rejected, = [event["receipt"]["error"] for event in events
                     if event["kind"] == "tool_result" and not event["receipt"]["ok"]]
        self.assertEqual(rejected["code"], "completion_unverified")
        self.assertIn("missing_instance_plan", rejected["message"])

    def test_connected_rooms_still_need_routes_for_every_flow_endpoint(self):
        patch, plan = self.instance_handoff_fixture()
        representative = plan | {"circulation": plan["circulation"][:1]}
        self.publish(0, 1, patch | {"instance_plan": representative})
        topology = self.store.read_revision(TOPOLOGY_KEY, 1)[0]
        self.assertEqual(topology["instance_connectivity"]["unreachable_node_ids"], [])
        self.assertEqual(topology["geometry_readiness"], {"status": "blocked", "blockers": [
            {"code": "incomplete_circulation_coverage", "affected_ids": ["patients", "brief:exam:2", "brief:exam:3"]},
        ]})

    def test_required_flow_has_to_reference_a_released_route(self):
        self.brief["requirements"].append({"id": "required_flow", "kind": "circulation", "entity_ids": [],
                                           "description": "患者经过候诊到诊室", "priority": "required",
                                           "status": "user_confirmed", "basis": "任务书"})
        patch, plan = self.instance_handoff_fixture()
        patch["basis"].append({"id": "requirement", "kind": "brief_requirement", "reference": "required_flow",
                               "statement": "记录任务书流线"})
        hard = {"id": "req", "kind": "circulation", "priority": "hard", "entity_ids": ["exam"],
                "description": "就诊流线", "applies_when": "门诊开放", "basis_ids": ["requirement"]}
        self.publish(0, 1, patch | {"constraints": [*patch["constraints"], hard], "instance_plan": plan})
        self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 1)[0]["geometry_readiness"]["blockers"], [
            {"code": "unmapped_required_circulation", "affected_ids": ["required_flow"]}])
        self.publish(1, 1, {"constraints": [hard | {"entity_ids": ["patients"]}], "instance_plan": plan})
        self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 2)[0]["geometry_readiness"]["status"], "ready")

    def test_version_three_readiness_is_historical_and_upgrade_rechecks_circulation(self):
        patch, plan = self.instance_handoff_fixture()
        self.publish(0, 1, patch | {"instance_plan": plan})
        legacy = self.store.read_revision(TOPOLOGY_KEY, 1)[0]
        legacy.pop("entrance_assignments")
        legacy["schema_version"] = 3
        legacy["instance_plan"]["circulation"] = plan["circulation"][:1]
        with TemporaryDirectory() as directory:
            self.store = Store(Path(directory) / "legacy.sqlite3")
            self.store.seed({BRIEF_KEY: self.brief, TOPOLOGY_KEY: legacy})
            validate_value(TOPOLOGY_KEY, SPATIAL_TOPOLOGY, legacy, self.store.read)
            self.publish(1, 1, {})
            self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 1)[0], legacy)
            upgraded = self.store.read_revision(TOPOLOGY_KEY, 2)[0]
            self.assertEqual(upgraded["instances"], legacy["instances"])
            self.assertEqual(upgraded["geometry_readiness"]["status"], "blocked")
            self.assertEqual(upgraded["geometry_readiness"]["blockers"][0]["code"], "incomplete_circulation_coverage")

    def test_entrance_assignments_gate_handoff_for_separate_networks(self):
        patch, plan = self.instance_handoff_fixture()
        extra = patch["nodes"][2] | {"id": "work_entry", "name": "辅助入口"}
        back = extra | {"id": "back", "name": "辅助走廊", "semantics": extra["semantics"] | {"type": "corridor"}}
        patch["nodes"] += [extra, back]
        patch["relations"].append(patch["relations"][0] | {"id": "back_access", "from_id": "work_entry", "to_id": "back"})
        plan["relations"].append({"from_id": "topology:work_entry:1", "to_id": "topology:back:1", "kind": "access"})
        self.publish(0, 1, patch | {"instance_plan": plan})
        topology = self.store.read_revision(TOPOLOGY_KEY, 1)[0]
        self.assertEqual(topology["instance_connectivity"]["unreachable_node_ids"], [])
        self.assertEqual(len(topology["instance_connectivity"]["components"]), 2)
        self.assertEqual(topology["geometry_readiness"]["blockers"], [
            {"code": "unassigned_entrance_targets", "affected_ids": ["back", "exam", "wait"]}])

        patient = {"id": "patient_access", "entrance_node_ids": ["hallway"], "target_node_ids": ["exam", "wait"],
                   "transit_node_ids": ["wait"], "basis_ids": ["decision"]}
        service = {"id": "service_access", "entrance_node_ids": ["work_entry"], "target_node_ids": ["back"],
                   "transit_node_ids": [], "basis_ids": ["decision"]}
        crossed = patient | {"entrance_node_ids": ["work_entry"]}
        self.publish(1, 1, {"entrance_assignments": [crossed, service], "instance_plan": plan})
        blocked = self.store.read_revision(TOPOLOGY_KEY, 2)[0]["geometry_readiness"]["blockers"]
        self.assertEqual(blocked[0]["code"], "unreachable_from_designated_entrance")
        self.assertIn("brief:exam:3", blocked[0]["affected_ids"])
        self.publish(2, 1, {"entrance_assignments": [patient | {"transit_node_ids": []}], "instance_plan": plan})
        blocked = self.store.read_revision(TOPOLOGY_KEY, 3)[0]["geometry_readiness"]["blockers"]
        self.assertEqual(blocked, [{"code": "unreachable_from_designated_entrance", "affected_ids": [
            "patient_access", "brief:exam:1", "brief:exam:2", "brief:exam:3"]}])
        with self.assertRaisesRegex(ToolError, "active entrance origins"):
            self.publish(3, 1, {"entrance_assignments": [patient | {"entrance_node_ids": ["back"]}],
                                "instance_plan": plan})
        self.publish(3, 1, {"entrance_assignments": [patient], "instance_plan": plan})
        self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 4)[0]["geometry_readiness"]["status"], "ready")

    def test_instance_plan_rejects_inactive_endpoints_conflicts_and_unconnected_routes(self):
        patch, plan = self.instance_handoff_fixture()
        invalid = (
            (plan | {"relations": [*plan["relations"], plan["relations"][0] | {"to_id": "brief:exam:99"}]},
             "active endpoints"),
            (plan | {"relations": [*plan["relations"], plan["relations"][0] | {"kind": "separate"}]},
             "conflicting instance relation"),
            (plan | {"circulation": [{"flow_id": "patients", "route": ["topology:hallway:1", "brief:wait:2",
                                                                       "brief:exam:1"]}]}, "explicit access"),
        )
        for instance_plan, message in invalid:
            with self.subTest(message=message), self.assertRaisesRegex(ToolError, message):
                self.publish(0, 1, patch | {"instance_plan": instance_plan})
        self.assertEqual(self.store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY], (0, None))

    def test_version_two_keeps_instance_ids_when_republished_without_a_plan(self):
        patch, _ = self.instance_handoff_fixture()
        self.publish(0, 1, patch)
        current = self.store.read_revision(TOPOLOGY_KEY, 1)[0]
        legacy = {key: value for key, value in current.items()
                  if key not in {"instance_plan", "instance_connectivity", "geometry_readiness", "entrance_assignments"}}
        legacy["schema_version"] = 2
        with TemporaryDirectory() as directory:
            self.store = Store(Path(directory) / "legacy.sqlite3")
            self.store.seed({BRIEF_KEY: self.brief, TOPOLOGY_KEY: legacy})
            self.publish(1, 1, {})
            migrated = self.store.read_revision(TOPOLOGY_KEY, 2)[0]
            self.assertEqual(migrated["instances"], legacy["instances"])
            self.assertEqual(migrated["geometry_readiness"]["status"], "blocked")

    def test_read_only_lead_can_read_but_cannot_delegate_publication(self):
        self.store.seed({BRIEF_KEY: self.brief})
        self.publish(0, 1, example_topology())
        state, events = self.run_graph([
            delegate("revise"),
            reply(call("read_artifact", {"key": TOPOLOGY_KEY, "revision": 1, "path": ["nodes"], "limit": 1})),
            finish(),
        ], "read_state", {"keys": [TOPOLOGY_KEY]})
        self.assertEqual(state["status"], "completed")
        self.assertIn("permission_denied", [e["receipt"]["error"]["code"] for e in events
                                           if e["kind"] == "tool_result" and not e["receipt"]["ok"]])
        self.assertEqual(state["evidence"][-1]["receipt"]["data"]["next_offset"], 1)
        self.assertEqual(self.store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][0], 1)

    def test_topology_gcn_receipt_is_advisory_and_reports_unavailable_weights(self):
        self.store.seed({BRIEF_KEY: self.brief})
        self.publish(0, 1, example_topology())
        candidate = {"from_id": "brief:exam:1", "to_id": "topology:hallway:1", "relation": "access", "logit": 2.0}
        with patch("tools.topology_gcn.score_instances", return_value={"candidates": [candidate]}):
            result = predict_access({"revision": 1}, self.store)
        self.assertEqual(result["candidates"], [candidate])
        self.assertEqual(result["unresolved_node_ids"], ["wait"])
        self.assertEqual(self.store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][0], 1)

        with patch.dict("os.environ", {"MEDIPLAN_GCN_PYTHON": str(self.store.path / "missing")}):
            _, events = self.run_graph([
                reply(call(TOOL_NAME, {"revision": 1})), delegate("revise"),
                reply(call(TOOL_NAME, {"revision": 1})), finish("blocked"), finish("blocked"),
            ], "topology", {"operation": "revise"})
        self.assertEqual([e["receipt"]["error"]["code"] for e in events
                          if e["kind"] == "tool_result" and e["receipt"]["tool"] == TOOL_NAME],
                         ["permission_denied", "prediction_unavailable"])

    def test_topology_gcn_withholds_confirmed_separation_across_room_and_group(self):
        topology = {
            "instances": [{"id": "a", "room_id": "exam", "node_id": "exam"},
                          {"id": "b", "room_id": "wait", "node_id": "wait"},
                          {"id": "c", "room_id": None, "node_id": "corridor"}],
            "relations": [{"from_id": "wait", "to_id": "corridor", "kind": "separate"}],
        }
        brief = {"rooms": [{"id": "exam", "group_id": "clinical"}, {"id": "wait", "group_id": "public"}],
                 "relationships": [{"from_id": "exam", "to_id": "public", "relation": "separate",
                                    "status": "user_confirmed"}]}
        ab = {"from_id": "b", "to_id": "a"}
        bc = {"from_id": "b", "to_id": "c"}
        ac = {"from_id": "a", "to_id": "c"}
        accepted, blocked = screen_separation([ab, bc, ac], topology, brief)
        with_instance_separation = topology | {"instance_plan": {"relations": [ac | {"kind": "separate"}]}}
        filtered, instance_blocked = screen_separation([ac], with_instance_separation, brief)
        self.assertEqual(filtered, [])
        self.assertEqual(instance_blocked, [ac | {"blocked_by": "topology_separation"}])
        self.assertEqual(accepted, [ac])
        self.assertEqual([row["blocked_by"] for row in blocked],
                         ["confirmed_brief_separation", "topology_separation"])

    def test_loses_completion_if_upstream_changes_after_publication(self):
        self.store.seed({BRIEF_KEY: self.brief})

        def change_brief_then_finish(_publish):
            self.store.commit("updated", key=BRIEF_KEY, expected_revision=1,
                              value=self.brief | {"summary": "修订后任务书"})
            return finish()

        state, events = self.run_graph([
            delegate("design"), publication(0, 1, example_topology()), change_brief_then_finish,
            finish("blocked"), finish(), finish("blocked"),
        ], "topology", {"operation": "design"})
        self.assertEqual(state["status"], "blocked")
        self.assertEqual([e["verified"] for e in events if e["kind"] == "completion_checked"], [False, False])
        self.assertTrue(self.store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY][2])

    def test_publish_partial_revision_replay_conflict_and_rebase(self):
        self.store.seed({"project": {}, BRIEF_KEY: self.brief | {"project_revision": 1}})
        mediplan(None, self.store)  # Record the existing brief's source through Core.
        patch = example_topology()
        first = self.publish(0, 1, patch, "initial")
        self.assertEqual(self.publish(0, 1, patch, "initial"), first)
        node = patch["nodes"][2] | {"name": "候诊交通走廊"}
        second = self.publish(1, 1, {"nodes": [node]})
        self.assertEqual(second["revision"], 2)
        with self.assertRaisesRegex(ToolError, "does not change the topology"):
            self.publish(2, 1, {})
        self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 1)[0]["nodes"], patch["nodes"])
        self.assertEqual(self.store.read_revision(TOPOLOGY_KEY, 2)[0]["nodes"], [*patch["nodes"][:2], node])
        with self.assertRaises(StaleState):
            self.publish(1, 1, {"summary": "并发旧版本"})
        self.store.commit("site", key="project", expected_revision=1, value={"changed": True})
        with self.assertRaisesRegex(ToolError, "project changed"):
            self.publish(2, 1, {"summary": "旧条件"})
        self.assertTrue(self.store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY][2])
        self.store.commit("new-brief", key=BRIEF_KEY, expected_revision=1,
                          value=self.brief | {"project_revision": 2}, dependencies=lambda _: [("project", 2)])
        with self.assertRaisesRegex(ToolError, "current formal design_brief revision 2"):
            self.publish(2, 1, {"summary": "旧版任务书"})
        with self.assertRaisesRegex(ToolError, "sources of"):
            read_artifact(self.store.read, TOPOLOGY_KEY, 2, describe=self.store.describe)
        history = read_artifact(self.store.read, TOPOLOGY_KEY, 2, path=["nodes"], historical=True,
                                read_revision=self.store.read_revision)
        self.assertEqual([row["value"]["id"] for row in history["items"]], ["exam", "wait", "hallway"])
        self.assertTrue(history["stale"])
        self.assertEqual(history["dependencies"], [{"key": BRIEF_KEY, "revision": 1}])
        self.assertEqual(self.publish(2, 2, {})["revision"], 3)
        self.assertFalse(self.store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY][2])

    def test_invalid_artifacts_never_create_a_version(self):
        self.store.seed({BRIEF_KEY: self.brief})
        base = example_topology()
        with self.assertRaisesRegex(ToolError, "formal quantity"):
            self.publish(0, 1, base | {"nodes": base["nodes"][1:]})
        for label, key, index, changes, reason in (
            ("quantity", "nodes", 1, {"quantity": 1}, "formal quantity"),
            ("taxonomy", "nodes", 0, {"semantics": base["nodes"][0]["semantics"] | {"scope": "invented"}}, "taxonomy scope"),
            ("route", "circulation", 0, {"route": ["hallway", "exam"]}, "direct access edge"),
            ("reference", "basis", 1, {"reference": "missing"}, "Unknown brief_requirement"),
            ("hard constraint", "constraints", 0, {"basis_ids": ["decision"]}, "hard constraint needs"),
            ("separation", "relations", 2, {"from_id": "exam", "to_id": "wait", "kind": "separate",
                                            "via_ids": []}, "conflicts with required separation"),
        ):
            with self.subTest(label=label):
                patch = deepcopy(base)
                patch[key][index].update(changes)
                with self.assertRaisesRegex(ToolError, reason):
                    self.publish(0, 1, patch)
        confirmed = deepcopy(base)
        confirmed["relations"] = confirmed["relations"][1:2]
        confirmed["circulation"] = []
        with self.assertRaisesRegex(ToolError, "confirmed brief relationship direct_access"):
            self.publish(0, 1, confirmed)
        self.assertEqual(self.store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY], (0, None))

    def test_requires_formal_brief_even_when_analyst_draft_exists(self):
        self.store.seed({"design_brief_draft": {"brief": self.brief}})
        with self.assertRaisesRegex(ToolError, "Publish a formal design_brief"):
            self.publish(0, 1, example_topology())

    def test_each_partition_of_confirmed_room_needs_its_access_edge(self):
        self.store.seed({BRIEF_KEY: self.brief})
        patch = example_topology()
        exam = patch["nodes"][0]
        patch["nodes"] = [exam | {"quantity": 10}, exam | {"id": "exam-wing-b", "quantity": 10}, *patch["nodes"][1:]]
        with self.assertRaisesRegex(ToolError, "confirmed brief relationship direct_access"):
            self.publish(0, 1, patch)
        patch["relations"].append(patch["relations"][0] | {"id": "r4", "from_id": "exam-wing-b"})
        self.assertEqual(self.publish(0, 1, patch)["revision"], 1)

    def test_only_topology_requirements_must_be_carried_into_hard_constraints(self):
        requirement = self.brief["requirements"][0] | {"id": "unrelated", "entity_ids": []}
        self.brief["requirements"].append(requirement | {"kind": "other", "description": "仅用于概念验收"})
        self.store.seed({BRIEF_KEY: self.brief})
        patch = example_topology()
        with self.assertRaisesRegex(ToolError, "each required access"):
            self.publish(0, 1, patch | {"constraints": []})
        self.assertEqual(self.publish(0, 1, patch)["revision"], 1)

    def instances_at(self, revision):
        value = self.store.read_revision(TOPOLOGY_KEY, revision)[0]
        return {row["id"]: row for row in value["instances"]}

    def test_legacy_topology_upgrades_with_instances_and_unresolved_counts(self):
        patch = example_topology()
        legacy = patch | {"schema_version": 1, "taxonomy_version": "0.4.0", "brief_revision": 1}
        self.store.seed({BRIEF_KEY: self.brief, TOPOLOGY_KEY: legacy})
        mediplan(None, self.store)
        self.assertEqual(self.publish(1, 1, {})["revision"], 2)
        prior = self.store.read_revision(TOPOLOGY_KEY, 1)
        self.assertEqual(prior[0], legacy)
        self.assertEqual(prior[2], [{"key": BRIEF_KEY, "revision": 1}])
        instances = self.instances_at(2)
        self.assertEqual(set(instances), {f"brief:exam:{i}" for i in range(1, 21)} | {"topology:hallway:1"})
        self.assertEqual(instances["brief:exam:1"],
                         {"id": "brief:exam:1", "node_id": "exam", "room_id": "exam", "group_id": "clinical",
                          "name": "普通诊室", "semantics": patch["nodes"][0]["semantics"]})

    def test_revised_counts_keep_active_ids_and_do_not_reuse_retired_ids(self):
        self.store.seed({BRIEF_KEY: self.brief})
        patch = example_topology()
        self.publish(0, 1, patch)
        exam = patch["nodes"][0]
        for brief_revision, quantity in ((2, 19), (3, 20)):
            rooms = [self.brief["rooms"][0] | {"count": {"value": quantity, "status": "user_confirmed",
                                                        "basis": "本轮调整"}}, self.brief["rooms"][1]]
            self.store.commit(f"brief-{brief_revision}", key=BRIEF_KEY, expected_revision=brief_revision - 1,
                              value=self.brief | {"rooms": rooms})
            self.publish(brief_revision - 1, brief_revision, {"nodes": [exam | {"quantity": quantity}]})
        before, reduced, restored = (self.instances_at(revision) for revision in (1, 2, 3))
        self.assertEqual(before.keys() - reduced.keys(), {"brief:exam:20"})
        self.assertEqual(restored.keys() - reduced.keys(), {"brief:exam:21"})
        self.assertTrue(all(restored[key] == row for key, row in reduced.items()))

    def test_repartition_keeps_ids_and_reports_disconnected_concept_nodes(self):
        self.store.seed({BRIEF_KEY: self.brief})
        patch = example_topology()
        self.publish(0, 1, patch)
        exam, _, corridor = patch["nodes"]
        entry = corridor | {"semantics": corridor["semantics"] | {"type": "entrance"}}
        isolated = corridor | {"id": "garden", "name": "庭院",
                               "semantics": corridor["semantics"] | {"type": "courtyard"}}
        additions = {
            "nodes": [exam | {"quantity": 18}, exam | {"id": "wing", "quantity": 2}, entry, isolated],
            "relations": [patch["relations"][0] | {"id": "wing-access", "from_id": "wing"}],
        }
        self.publish(1, 1, additions)
        instances = self.instances_at(2)
        self.assertEqual({k for k, row in instances.items() if row["node_id"] == "wing"},
                         {"brief:exam:19", "brief:exam:20"})
        self.assertEqual(set(instances) - set(self.instances_at(1)), {"topology:garden:1"})
        report = self.store.read_revision(TOPOLOGY_KEY, 2)[0]["connectivity"]
        self.assertEqual(report, {"components": [["exam", "hallway", "wait", "wing"], ["garden"]],
                                  "entrance_node_ids": ["hallway"], "isolated_node_ids": ["garden"],
                                  "unreachable_node_ids": ["garden"]})

    def test_removing_a_formal_room_retires_its_instances(self):
        patch = example_topology()
        closet = self.brief["rooms"][0] | {"id": "closet", "name": "库房"}
        brief = self.brief | {"rooms": [*self.brief["rooms"], closet]}
        node = patch["nodes"][0] | {"id": "closet_node", "name": "库房", "room_id": "closet"}
        self.store.seed({BRIEF_KEY: brief})
        self.publish(0, 1, patch | {"nodes": [*patch["nodes"], node]})
        self.store.commit("remove-room", key=BRIEF_KEY, expected_revision=1, value=self.brief)
        self.publish(1, 2, {"remove_nodes_ids": ["closet_node"]})
        self.store.commit("add-room", key=BRIEF_KEY, expected_revision=2, value=brief)
        self.publish(2, 3, {"nodes": [node]})
        first, second, third = (self.instances_at(revision) for revision in (1, 2, 3))
        self.assertEqual(first.keys() - second.keys(), {f"brief:closet:{i}" for i in range(1, 21)})
        self.assertEqual(third.keys() - second.keys(), {f"brief:closet:{i}" for i in range(21, 41)})
