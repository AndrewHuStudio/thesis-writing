import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.model import ModelError, decode
from core.store import Store
from core.tools import ToolError
from mediplan import graph_config, mediplan
from test_runtime import ScriptedModel, area_goal, call, delegate, finish, reply


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "project.sqlite3"
        self.store = Store(self.path)

    def run_graph(self, model, input):
        config = graph_config(str(uuid4()))
        with SqliteSaver.from_conn_string(str(self.path)) as saver, tracing_context(enabled=False):
            graph = mediplan(model, self.store, checkpointer=saver)
            events = list(graph.stream(input, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"))
            return graph.get_state(config).values, [event for _, event in events]

    @staticmethod
    def receipt(state, tool):
        return next(receipt for item in state["messages"] if item["role"] == "tool"
                    if (receipt := decode(item["content"]))["tool"] == tool)

    def test_parallel_reviews_overlap_and_aggregate_read_only_evidence(self):
        main, alternate = "area_schedule", "area_alternative"
        self.store.seed({main: [{"id": "A", "count": None, "target_net_m2": 10}],
                         alternate: [{"id": "B", "count": 3, "target_net_m2": 12.5}]})
        barrier = Barrier(2, timeout=8)
        jobs = [{"agent": "reviewer", "assignment": key, "task_scope": {"schedules": [key]}} for key in (main, alternate)]

        class Model:
            def complete(self, messages, tools, publish):
                names = {tool["function"]["name"] for tool in tools}
                if "delegate_parallel" in names:
                    return finish() if messages[-1]["role"] == "tool" else reply(call("delegate_parallel", {"assignments": jobs}))
                assert names == {"finish", "check_area", "read_state", "read_artifact", "record_context"}
                if messages[-1]["role"] == "tool":
                    return finish()
                barrier.wait()
                return reply(call("check_area", {"schedule": messages[-1]["content"], "expected_revision": 1}))

        state, events = self.run_graph(Model(), area_goal("Compare the two independent schedules", "area_review", (main, alternate)))
        self.assertEqual(state["status"], "completed")
        handoffs = self.receipt(state, "delegate_parallel")["data"]["assignments"]
        self.assertEqual(len({item["task_id"] for item in handoffs}), 2)
        self.assertEqual(handoffs[0]["feedback"][0]["affected_entities"], ["A"])
        self.assertEqual(handoffs[1]["completion"]["reviews"][0]["net_m2"], 37.5)
        self.assertEqual([item["arguments"]["schedule"] for item in state["evidence"]], [main, alternate])
        self.assertEqual(self.store.read(["area_review_report"])["area_review_report"], (0, None))
        self.assertEqual(len([event for event in events if event["kind"] == "delegated"]), 2)

    def test_parallel_rejects_duplicate_scopes_before_dispatch(self):
        job = {"agent": "reviewer", "assignment": "Review the primary list", "task_scope": {"schedules": ["area_schedule"]}}
        model = ScriptedModel(reply(call("delegate_parallel", {"assignments": [job, job | {"assignment": "Repeat"}]})), finish())
        state, events = self.run_graph(model, {"goal": "Verify scheduling guard", "task_type": "conversation"})
        self.assertEqual(self.receipt(state, "delegate_parallel")["error"]["code"], "invalid_input")
        self.assertFalse(any(event["kind"] == "delegated" for event in events))

    def test_parallel_reports_failed_worker_without_discarding_successful_review(self):
        main, alternate = "area_schedule", "area_alternative"
        self.store.seed({main: [{"id": "A", "count": 2, "target_net_m2": 10}]})
        jobs = [{"agent": "reviewer", "assignment": key, "task_scope": {"schedules": [key]}} for key in (main, alternate)]

        class Model:
            def complete(self, messages, tools, publish):
                if any(item["function"]["name"] == "delegate_parallel" for item in tools):
                    if messages[-1]["role"] != "tool":
                        return reply(call("delegate_parallel", {"assignments": jobs}))
                    receipt = decode(messages[-1]["content"])
                    return finish() if receipt["tool"] == "delegate_parallel" else finish("blocked")
                if messages[-1]["content"] == alternate:
                    raise ModelError("Synthetic worker failed")
                if messages[-1]["role"] == "tool":
                    return finish()
                return reply(call("check_area", {"schedule": main, "expected_revision": 1}))

        state, _ = self.run_graph(Model(), area_goal("Review two scopes", "area_review", (main, alternate)))
        self.assertEqual(state["status"], "blocked")
        batch = self.receipt(state, "delegate_parallel")["data"]["assignments"]
        self.assertEqual([item["status"] for item in batch], ["completed", "failed"])
        self.assertEqual([item["arguments"]["schedule"] for item in state["evidence"]], [main])
        self.assertEqual(self.receipt(state, "finish")["error"]["code"], "completion_unverified")

    def test_transitive_invalidation_preserves_history_and_blocks_stale_dependencies(self):
        self.store.seed({"requirements": {"count": 2}, "independent": {"name": "unaffected"}})
        self.store.commit("topology-1", key="topology", expected_revision=0, value={"rooms": 2},
                          dependencies=lambda _: [("requirements", 1)])
        self.store.commit("layout-1", key="layout", expected_revision=0, value={"rooms": 2},
                          dependencies=lambda _: [("topology", 1)])
        with self.assertRaisesRegex(ToolError, "already depends"):
            self.store.commit("cycle", key="requirements", expected_revision=1, value={"count": 2},
                              dependencies=lambda _: [("layout", 1)])
        self.assertIsNone(self.store.read_revision("requirements", 2))
        self.store.commit("requirements-2", key="requirements", expected_revision=1, value={"count": 3})
        current = self.store.describe(["requirements", "topology", "layout", "independent"])
        self.assertEqual({key for key, row in current.items() if row[2]}, {"topology", "layout"})
        self.assertEqual(self.store.read_revision("requirements", 1), ({"count": 2}, False, []))
        self.assertEqual(self.store.read_revision("layout", 1), ({"rooms": 2}, True, [{"key": "topology", "revision": 1}]))
        with self.assertRaisesRegex(ToolError, "Regenerate"):
            self.store.commit("layout-2", key="layout", expected_revision=1, value={"rooms": 3},
                              dependencies=lambda _: [("topology", 1)])
        self.assertIsNone(self.store.read_revision("layout", 2))
        self.store.commit("topology-2", key="topology", expected_revision=1, value={"rooms": 3},
                          dependencies=lambda _: [("requirements", 2)])
        self.store.commit("layout-2", key="layout", expected_revision=1, value={"rooms": 3},
                          dependencies=lambda _: [("topology", 2)])
        self.assertEqual(self.store.describe(["layout"])["layout"], (2, {"rooms": 3}, False))

    def test_v2_database_seeds_history_from_saved_current_revisions(self):
        path = self.path.with_name("legacy.sqlite3")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE project_state (key TEXT PRIMARY KEY, revision INTEGER NOT NULL, value TEXT NOT NULL)")
            db.execute("INSERT INTO project_state VALUES ('area_schedule', 7, '[]')")
            db.execute("INSERT INTO project_state VALUES ('area_memo', 3, ?)",
                       ('{"source":"area_schedule","source_revision":6,"net_m2":50}',))
            db.execute("PRAGMA user_version = 2")
        legacy = Store(path)
        mediplan(ScriptedModel(), legacy)
        self.assertIsNone(legacy.read_revision("area_schedule", 6))
        self.assertEqual(legacy.read_revision("area_schedule", 7), ([], False, []))
        self.assertTrue(legacy.describe(["area_memo"])["area_memo"][2])

    def test_review_stalls_on_distinct_unchanged_revisions_and_resolves_after_recheck(self):
        key, report = "area_schedule", "area_review_report"
        raw = [{"id": "A-01", "count": None, "target_net_m2": 25}]
        self.store.seed({key: raw})

        def inspect(source_revision, expected_report):
            publish = reply(call("publish_area_review", {"sources": {key: source_revision}, "expected_revision": expected_report}))
            state, _ = self.run_graph(ScriptedModel(delegate("Independently publish the verified review"), publish, finish(), finish()),
                                      area_goal("Review the current revision", "area_review"))
            self.assertEqual(state["status"], "completed")
            return self.receipt(state, "delegate")["data"]

        original = inspect(1, 0)["feedback"][0]
        self.assertEqual(original["source_agent"], "reviewer")
        self.assertEqual(original["artifact_refs"], [{"key": key, "revision": 1}, {"key": report, "revision": 1}])
        for revision in (2, 3):
            self.store.commit(f"revision-{revision}", key=key, expected_revision=revision - 1, value=raw)
            self.assertTrue(self.store.describe([report])[report][2])
            handoff = inspect(revision, revision - 1)
            self.assertEqual(handoff["feedback"][0]["issue_id"], original["issue_id"])
            self.assertEqual(handoff["revisions"][0]["status"], "unchanged" if revision == 2 else "stalled")
        repeated = inspect(3, 3)
        self.assertEqual(repeated["revisions"][0]["before"]["revision"], 2)
        self.store.commit("repair", key=key, expected_revision=3, value=[raw[0] | {"count": 2}])
        model = ScriptedModel(reply(call("read_artifact", {"key": report, "revision": 4})),
                              reply(call("read_artifact", {"key": report, "revision": 1, "historical": True})), finish())
        archived, _ = self.run_graph(model, {"goal": "Inspect archived results", "task_type": "conversation"})
        receipts = [decode(item["content"]) for item in archived["messages"] if item["role"] == "tool"]
        self.assertEqual(receipts[0]["error"]["code"], "stale_artifact")
        self.assertTrue(receipts[1]["data"]["historical"])
        verified = inspect(4, 4)
        self.assertNotIn("feedback", verified)
        self.assertEqual(verified["revisions"][0]["status"], "resolved")
        self.assertEqual(verified["revisions"][0]["resolved_issue_ids"], [original["issue_id"]])
        self.assertFalse(self.store.describe([report])[report][2])


if __name__ == "__main__":
    unittest.main()
