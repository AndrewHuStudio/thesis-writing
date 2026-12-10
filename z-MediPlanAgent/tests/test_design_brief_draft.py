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
from test_requirements import confirmed, create, delegate, example_brief, publish, update
from test_runtime import ScriptedModel, call, finish, reply
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, DRAFT, DRAFT_KEY, PUBLISH_BRIEF
from tools.read_brief_draft import READ_BRIEF_DRAFT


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
        plan = {"room_types": 2, "room_names": [r["name"] for r in brief["rooms"]],
                "room_specific_requirements": True}
        state, receipts = self.run_turn("分批策划", [
            delegate("draft"), create(0, 0, first_batch, coverage=plan),
            publish(0, 1), finish("blocked"),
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
            delegate("draft"), reply(call(READ_BRIEF_DRAFT, {"view": "rooms", "revision": 1})),
            update(1, {"rooms": [second_room], "relationships": brief["relationships"]}),
            publish(0, 1), publish(0, 2), update(2, {"requirements": requirements}), publish(0, 3), finish(), finish(),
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
                           produce=partial(CREATE_BRIEF_DRAFT.run, {
                               "expected_revision": 0, "base_revision": 1,
                               "patch": {"rooms": [bad_room]},
                           }), validate=partial(validate_value, DRAFT_KEY, DRAFT))

        def commit_formal(expected_revision):
            return self.store.publish("publish", key=BRIEF_KEY, expected_revision=expected_revision, request="publish",
                                      produce=partial(PUBLISH_BRIEF.run, {"draft_revision": 1}),
                                      validate=partial(validate_value, BRIEF_KEY, DESIGN_BRIEF))

        with self.assertRaisesRegex(ToolError, "Unknown group"):
            commit_formal(1)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))
        revised = brief | {"summary": "另一个已发布的有效版本"}
        self.store.commit("other", key=BRIEF_KEY, expected_revision=1, value=revised)
        with self.assertRaisesRegex(ToolError, "predates formal brief revision 2"):
            commit_formal(2)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, revised))

    def test_staged_revision_inherits_untouched_formal_data(self):
        brief = example_brief()
        self.store.seed({BRIEF_KEY: brief})
        net_area = confirmed(20, "用户调整为20平方米")
        state, _ = self.run_turn("仅调整普通诊室", [
            delegate("revise"), create(0, 1, {"rooms": [{"id": "exam", "unit_net_m2": net_area}]}),
            publish(1, 1), finish(), finish(),
        ], operation="revise")
        self.assertEqual(state["status"], "completed")
        self.assertEqual(state["completion_result"]["artifact"], {"key": BRIEF_KEY, "revision": 2})
        expected = example_brief()
        expected["rooms"][0]["unit_net_m2"] = net_area
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, expected))
        self.assertEqual(self.store.read_revision(BRIEF_KEY, 1)[0], brief)

    def test_ordinary_publication_can_recover_from_an_unreported_issue_id(self):
        brief = example_brief()
        unknown = "00000000-0000-0000-0000-000000000001"
        bogus = {"expected_revision": 0, "draft_revision": 1,
                 "issue_responses": [{"issue_id": unknown, "change": "按用户需求编制"}]}
        state, receipts = self.run_turn("编制正式任务书", [
            delegate("draft"), create(0, 0, brief), reply(call(PUBLISH_BRIEF.name, bogus)),
            reply(call(PUBLISH_BRIEF.name, bogus | {"issue_responses": []})), finish(), finish(),
        ])
        rejected, = [item["error"] for item in receipts if not item["ok"]]
        self.assertEqual(rejected["code"], "invalid_issue_response")
        self.assertEqual(rejected["affected_entities"], [unknown])
        self.assertIn("omit issue_responses", rejected["message"])
        self.assertEqual(state["status"], "completed")
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))

    def test_projected_reads_and_delta_edits_preserve_downstream_until_publication(self):
        brief = example_brief()
        brief["requirements"] = [room_requirement(brief["rooms"][0])]
        self.store.seed({BRIEF_KEY: brief})
        self.store.commit("downstream", key="example_topology", expected_revision=0, value={"nodes": []},
                          dependencies=lambda _: [(BRIEF_KEY, 1)])
        state, receipts = self.run_turn("修改依据与面积", [
            delegate("revise"), create(0, 1, coverage={"room_types": 2}),
            reply(call(READ_BRIEF_DRAFT, {"view": "summary"})),
            reply(call(READ_BRIEF_DRAFT, {"view": "group", "group_id": "clinical", "limit": 1,
                                         "requirement_id": "unused_filter"})),
            reply(call(READ_BRIEF_DRAFT, {"view": "group", "group_id": "clinical", "limit": 1,
                                         "offset": 1, "revision": 1})),
            reply(call(READ_BRIEF_DRAFT, {"view": "areas", "group_id": "clinical"})),
            update(1, {"requirements": [{"id": "req_exam", "basis": "Updated design evidence"}],
                       "rooms": [{"id": "exam", "unit_net_m2": confirmed(20, "Updated net area")}]}),
            reply(call(READ_BRIEF_DRAFT, {"view": "requirements", "requirement_id": "req_exam"})),
            finish("blocked"), finish("blocked"),
        ], operation="revise")
        self.assertEqual(state["status"], "blocked")
        summary, group_first, group_next, areas, requirement = [r["data"] for r in receipts if r["tool"] == READ_BRIEF_DRAFT]
        self.assertEqual(summary["counts"]["rooms"], 2)
        self.assertNotIn("rooms", summary)
        self.assertEqual(group_first["next_offset"], 1)
        self.assertEqual(group_next["items"][0]["value"]["id"], "wait")
        self.assertEqual((areas["known_net_m2"], areas["net_m2"], areas["missing_room_types"]), (360, None, 1))
        self.assertEqual(requirement["requirement"], brief["requirements"][0] | {"basis": "Updated design evidence"})
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))
        self.assertFalse(self.store.describe(["example_topology"])["example_topology"][2])

        state, _ = self.run_turn("发布已校验任务书", [
            delegate("revise"),
            update(2, {"remove_room_ids": ["wait"],
                       "remove_relationships": [{"from_id": "wait", "to_id": "exam", "relation": "near"}],
                       "site": {"site_m2": confirmed(3200, "Updated site area")}}, coverage={"room_types": 1}),
            publish(1, 3), finish(), finish(),
        ], operation="revise")
        self.assertEqual(state["status"], "completed")
        self.assertTrue(self.store.describe(["example_topology"])["example_topology"][2])
        _, published = self.store.read([BRIEF_KEY])[BRIEF_KEY]
        self.assertEqual([room["id"] for room in published["rooms"]], ["exam"])
        self.assertEqual(published["relationships"], [])
        self.assertEqual(published["site"], brief["site"] | {"site_m2": confirmed(3200, "Updated site area")})

    def test_large_draft_can_publish_once_after_six_incremental_updates(self):
        original = example_brief()
        template = original["rooms"][0]
        rooms = [template | {"id": f"room_{index}", "name": f"Room {index}"} for index in range(60)]
        coverage = {"room_types": 60, "room_names": [room["name"] for room in rooms],
                    "room_specific_requirements": True}
        initial = original | {"rooms": [], "relationships": []}
        batches = [rooms[start:start + 10] for start in range(0, len(rooms), 10)]
        edits = [update(revision, {"rooms": batch, "requirements": [room_requirement(room) for room in batch]})
                 for revision, batch in enumerate(batches, start=1)]
        state, receipts = self.run_turn("批量编制60种空间", [
            delegate("draft"), create(0, 0, initial, coverage=coverage), *edits,
            publish(0, 7), finish(), finish(),
        ])
        self.assertEqual(state["status"], "completed")
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (
            1, initial | {"rooms": rooms, "requirements": [room_requirement(room) for room in rooms]},
        ))
        self.assertTrue(all(receipt["ok"] for receipt in receipts))
