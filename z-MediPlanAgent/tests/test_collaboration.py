import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Barrier


from core.store import Store
from core.tools import ToolError
from mediplan import mediplan
from concurrent.futures import ThreadPoolExecutor

from core.delegation import install_parallel
from core.runtime import State, identity, parse
from langgraph.graph import StateGraph
from test_runtime import ToolCheck, call, runtime_for


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "project.sqlite3"
        self.store = Store(self.path)

    def test_parallel_read_only_scope_and_evidence(self):
        main, alternate = "area_schedule", "area_alternative"
        self.store.seed({main: [{"id": "A", "count": None, "target_net_m2": 10}],
                         alternate: [{"id": "B", "count": 3, "target_net_m2": 12.5}]})
        runtime = runtime_for(self.store)
        barrier = Barrier(2, timeout=8)

        def check(key):
            worker = ToolCheck(runtime, "analyst", "area_analysis", schedules=[key], read_only=True)
            self.assertEqual(set(worker.tools()), {"finish", "check_area", "read_state", "read_artifact", "record_context"})
            barrier.wait()
            return worker.tools()["check_area"].run({"schedule": key, "expected_revision": 1})

        with ThreadPoolExecutor(2) as pool:
            incomplete, complete = pool.map(check, (main, alternate))
        self.assertEqual(incomplete["missing_ids"], ["A"])
        self.assertEqual(complete["net_m2"], 37.5)

    def test_parallel_rejects_duplicate_scopes_before_dispatch(self):
        runtime = runtime_for(self.store)
        lead = ToolCheck(runtime, "lead")
        jobs = [dict(agent="analyst", assignment=key, task_scope=dict(operation="area", schedules=[key]))
                for key in ("area_schedule", "area_alternative")]
        route = install_parallel(StateGraph(State), runtime, [runtime.agents["analyst"]],
                                 lead.tools()["delegate_parallel"], parse, identity, lambda s: "choose", ["choose"])
        duplicate = [jobs[0], jobs[0] | {"assignment": "Repeat"}]
        self.assertEqual(route(lead.state, call("delegate_parallel", {"assignments": duplicate})), "execute")
        lead.rejected("invalid_input", "delegate_parallel", assignments=duplicate)
        self.assertFalse(any(e["kind"] == "delegated" for e in lead.events))
        pending = route(lead.state, call("delegate_parallel", {"assignments": jobs}))
        self.assertEqual(len({job.arg["child_id"] for job in pending}), 2)
        self.assertEqual([job.arg["scope"] for job in pending], [job["task_scope"] for job in jobs])

    def test_failed_review_does_not_discard_successful_evidence(self):
        self.store.seed({"area_schedule": [{"id": "A", "count": 2, "target_net_m2": 10}]})
        runtime = runtime_for(self.store)
        analyst = ToolCheck(runtime, "analyst", "area_analysis", read_only=True, schedules=["area_schedule"])
        analyst.accepted("check_area", schedule="area_schedule", expected_revision=1)
        other = ToolCheck(runtime, "analyst", "area_analysis", read_only=True, schedules=["area_alternative"])
        self.assertFalse(other.execute("check_area", schedule="area_alternative", expected_revision=1)["ok"])
        lead = ToolCheck(runtime, "lead", "area_analysis", schedules=["area_schedule", "area_alternative"])
        lead.state["evidence"] = analyst.state["evidence"] + other.state["evidence"]
        with self.assertRaises(ToolError):
            lead.completion()
        self.assertEqual(analyst.completion()["totals"][0]["net_m2"], 20)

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
        mediplan(None, legacy)
        self.assertIsNone(legacy.read_revision("area_schedule", 6))
        self.assertEqual(legacy.read_revision("area_schedule", 7), ([], False, []))
        self.assertTrue(legacy.describe(["area_memo"])["area_memo"][2])

if __name__ == "__main__":
    unittest.main()
