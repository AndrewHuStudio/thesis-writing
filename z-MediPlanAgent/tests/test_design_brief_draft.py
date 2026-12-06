import tempfile
import unittest
from functools import partial
from pathlib import Path
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.artifacts import validate_value
from core.store import Store
from core.tools import ToolError
from mediplan import continue_graph, graph_config, mediplan
from test_requirements import confirmed, delegate, example_brief
from test_runtime import ScriptedModel, call, finish, reply
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.design_brief_draft import DRAFT, DRAFT_KEY, PROMOTE_BRIEF, STAGE_BRIEF


def stage(expected_revision, patch, **options):
    return reply(call(STAGE_BRIEF.name, {"expected_revision": expected_revision, "patch": patch, **options}))


def promote(expected_revision, draft_revision):
    return reply(call(PROMOTE_BRIEF.name, {"expected_revision": expected_revision, "draft_revision": draft_revision}))


def room_requirement(room):
    return {"id": f"req_{room['id']}", "kind": "service", "entity_ids": [room["id"]],
            "priority": "preferred", "description": "满足使用条件",
            "status": "inferred", "basis": "概念策划建议"}


class DraftTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.sqlite3"
        self.store = Store(self.path)
        self.config = graph_config(str(uuid4()))

    def run_turn(self, goal, responses, operation="draft"):
        model = ScriptedModel(*responses)
        options = {"task_type": "requirements", "task_scope": {"operation": operation}}
        with SqliteSaver.from_conn_string(str(self.path)) as saver, tracing_context(enabled=False):
            graph = mediplan(model, Store(self.path), checkpointer=saver)
            snapshot = graph.get_state(self.config)
            args = continue_graph(snapshot, goal, options)[1] if snapshot.values else {"goal": goal, **options}
            events = list(graph.stream(args, self.config, stream_mode="custom", subgraphs=True))
            state = graph.get_state(self.config).values
        return state, [e["receipt"] for _, e in events if e["kind"] == "tool_result"]

    def test_partial_brief_remains_private_and_can_be_completed_after_reopening(self):
        brief = example_brief()
        first_room, second_room = brief["rooms"]
        first_batch = brief | {"rooms": [first_room], "relationships": []}
        plan = {"base_revision": 0, "coverage": {"room_types": 2, "room_names": [r["name"] for r in brief["rooms"]],
                                                 "room_specific_requirements": True}}
        state, receipts = self.run_turn("分批策划", [
            delegate("draft"), stage(0, first_batch, begin=plan),
            promote(0, 1), finish("blocked"),
            reply(call("read_state", {"keys": [DRAFT_KEY]})), finish(), finish("blocked"),
        ])
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (0, None))
        self.assertEqual(self.store.read([DRAFT_KEY])[DRAFT_KEY][0], 1)
        self.assertEqual([r["error"]["code"] for r in receipts if not r["ok"]],
                         ["draft_incomplete", "invalid_input", "completion_unverified"])
        handoff, = [r["data"] for r in receipts if r["tool"] == "delegate"]
        self.assertEqual(handoff["artifacts"], [])

        requirements = [room_requirement(room) for room in brief["rooms"]]
        state, receipts = self.run_turn("补完草稿后统一发布", [
            delegate("draft"), reply(call("read_artifact", {"key": DRAFT_KEY, "revision": 1, "path": ["brief", "rooms"]})),
            stage(1, {"rooms": [second_room], "relationships": brief["relationships"]}),
            promote(0, 1), promote(0, 2), stage(2, {"requirements": requirements}), promote(0, 3), finish(), finish(),
        ])
        self.assertEqual(state["status"], "completed")
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief | {"requirements": requirements}))
        self.assertEqual([r["error"]["code"] for r in receipts if not r["ok"]], ["stale_draft", "draft_incomplete"])
        handoff, = [r["data"] for r in receipts if r["tool"] == "delegate"]
        self.assertEqual(handoff["artifacts"], [{"key": BRIEF_KEY, "revision": 1}])

    def test_publish_validator_rejects_invalid_reference_and_formal_base_race(self):
        brief = example_brief()
        self.store.seed({BRIEF_KEY: brief})
        bad_room = {"id": "exam", "group_id": "unknown"}
        self.store.publish("stage", key=DRAFT_KEY, expected_revision=0, request="stage",
                           produce=partial(STAGE_BRIEF.run, {
                               "expected_revision": 0, "begin": {"base_revision": 1, "coverage": {}},
                               "patch": {"rooms": [bad_room]},
                           }), validate=partial(validate_value, DRAFT_KEY, DRAFT))

        def publish(expected_revision):
            return self.store.publish("publish", key=BRIEF_KEY, expected_revision=expected_revision, request="publish",
                                      produce=partial(PROMOTE_BRIEF.run, {"draft_revision": 1}),
                                      validate=partial(validate_value, BRIEF_KEY, DESIGN_BRIEF))

        with self.assertRaisesRegex(ToolError, "Unknown group"):
            publish(1)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))
        revised = brief | {"summary": "另一个已发布的有效版本"}
        self.store.commit("other", key=BRIEF_KEY, expected_revision=1, value=revised)
        with self.assertRaisesRegex(ToolError, "predates formal brief revision 2"):
            publish(2)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, revised))

    def test_staged_revision_inherits_untouched_formal_data(self):
        brief = example_brief()
        self.store.seed({BRIEF_KEY: brief})
        net_area = confirmed(20, "用户调整为20平方米")
        state, _ = self.run_turn("仅调整普通诊室", [
            delegate("revise"), stage(0, {"rooms": [{"id": "exam", "unit_net_m2": net_area}]},
                                      begin={"base_revision": 1, "coverage": {}}),
            promote(1, 1), finish(), finish(),
        ], operation="revise")
        self.assertEqual(state["status"], "completed")
        self.assertEqual(state["completion_result"]["artifact"], {"key": BRIEF_KEY, "revision": 2})
        expected = example_brief()
        expected["rooms"][0]["unit_net_m2"] = net_area
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, expected))
        self.assertEqual(self.store.read_revision(BRIEF_KEY, 1)[0], brief)
