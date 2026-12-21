import unittest

from agents.decision_context import CONTRACT, project_request
from core.context import prepare_context
from core.model import decode, encode
from test_runtime import call, reply


def exchange(name, args, data, identifier="old"):
    return [reply(call(name, args, identifier=identifier)),
            {"role": "tool", "tool_call_id": identifier,
             "content": encode({"tool": name, "ok": True, "data": data, "call_id": identifier})}]


class InputEfficiencyTests(unittest.TestCase):
    def test_new_task_excludes_old_handoffs_but_keeps_user_conditions(self):
        history = [{"role": "user", "content": "保留北侧入口"}]
        history += exchange("delegate", {"goal": "检查"}, {"message": "old delivery"})
        history += exchange("finish", {"message": "old delivery"}, {"status": "completed"}, "done")
        history.append({"role": "user", "content": "只改候诊厅"})
        result = prepare_context({"role": "system", "content": "lead"}, history, [],
                                 task_start=5, read_keys=())
        self.assertNotIn("old delivery", encode(result.messages))
        self.assertEqual([m for m in result.messages if m["role"] == "user"], [history[0], history[-1]])
        self.assertIn("old delivery", encode(history))

    def test_old_read_retains_exact_query_and_actual_range(self):
        ref = {"key": "floor_layout", "revision": 1}
        args = ref | dict(item_ids=["A", "B"], historical=True, limit=1, path=["plan", "rooms"])
        data = dict(artifact=ref, historical=True, item_ids=args["item_ids"], path=args["path"],
                    offset=0, next_offset=1, total=2, items=[dict(index=15, value={"id": "B"})])
        contract = dict(task_type="layout", scope=dict(operation="compose"),
                        project_work={"floor_layout": dict(revision=2)})
        messages = [dict(role="system", content="role" + CONTRACT + encode(contract))]
        messages += exchange("read_artifact", args, data)
        messages += exchange("read_state", {"keys": ["floor_layout"]}, {}, "latest")
        result, _ = project_request(messages, [])
        saved = decode(result[2]["content"])["data"]
        self.assertEqual(saved["item_ids"], ["A", "B"])
        self.assertEqual(saved["returned_ids"], ["B"])
        self.assertEqual(saved["next_offset"], 1)
        self.assertTrue(saved["historical"])
        self.assertNotIn("items", saved)


    def test_page_coverage_uses_actual_rows_and_preserves_restore(self):
        from core.artifacts import read_artifact
        from core.repeated_calls import page_overlap
        read = lambda keys: {"a": (1, [{"id": "x"}, {"id": "y"}, {"id": "z"}])}
        first = read_artifact(read, "a", 1, limit=2)
        second = read_artifact(read, "a", 1, offset=1, limit=2)
        self.assertEqual(page_overlap(second, [first])["kind"], "partial_overlap")
        self.assertEqual(page_overlap(first, [first])["kind"], "same_page")
        self.assertEqual(page_overlap(read_artifact(read, "a", 1, item_ids=["y"]), [first])["kind"], "covered")
        for changed in ({"path": ["new"]}, {"historical": True}, {"stale": True},
                        {"artifact": {"key": "a", "revision": 2}}, {"dependencies": [{"revision": 2}]}):
            self.assertIsNone(page_overlap(first | changed, [first]))
        self.assertIsNone(page_overlap(read_artifact(read, "a", 1, offset=2), [first]))
        self.assertIsNone(page_overlap(first, [first | {"items": [{"index": 0, "expand": True}]}]))

    def test_repeated_observations_pause_then_resume_with_original_evidence(self):
        import tempfile
        from pathlib import Path
        from langgraph.checkpoint.memory import InMemorySaver
        from core.runtime import Agent, Runtime
        from core.store import Store
        from mediplan import graph_config, continue_graph
        from test_runtime import ScriptedModel, finish
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "project.sqlite3")
            store.seed({"schedule": [{"id": "R1"}, {"id": "R2"}]})
            calls = [reply(call("read_artifact", {"key": "schedule", "revision": 1},
                                identifier=str(i))) for i in range(5)]
            model = ScriptedModel(*calls, finish())
            role = Agent("lead", "coordinate", "lead", read_keys=("schedule",))
            graph = Runtime(model, store, [role], load_prompt=lambda _: "Do work").graph(
                "lead", checkpointer=InMemorySaver())
            config = graph_config("repeat")
            graph.invoke(dict(goal="read", task_type="read_state", task_scope={"keys": ["schedule"]}), config)
            paused = graph.get_state(config)
            self.assertEqual(paused.values["stop_reason"], "no_progress")
            self.assertTrue(paused.interrupts)
            self.assertEqual(len(model.requests), 5)
            self.assertIn("same_page", encode(model.requests[-1][0]))
            self.assertEqual(paused.values["pause_detail"]["consecutive"], 4)
            _, command = continue_graph(paused, "确认使用已核实清单")
            resumed = graph.invoke(command, config)
            self.assertEqual(resumed["status"], "completed")
            self.assertEqual(len(resumed["evidence"]), 5)
            self.assertEqual(resumed["work_id"], paused.values["work_id"])

    def test_real_layout18_comparison_is_read_only_and_version_bound(self):
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path
        from core.store import Store
        from core.tools import ToolError
        from core.workspace import ACCEPTANCE
        from experiments.input_replay import CASES, restore
        from tools.reviewer.recheck import compare_floors
        import os
        archive = Path(os.environ.get("MEDIPLAN_REPLAY_ROOT", ACCEPTANCE / "performance")).resolve()
        for case, revision in zip(CASES, [3, 2]):
            path = (archive / case).parent / "project.sqlite3"
            if not path.is_file():
                self.skipTest("Phase 1.6 local checkpoint archive absent")
            with (tempfile.TemporaryDirectory() as tmp,
                  closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as source):
                store = Store(Path(tmp) / "scratch.sqlite3")
                for key, rev in source.execute("SELECT key,revision FROM artifact_revisions ORDER BY rowid"):
                    restore(source, store, key, rev)
                args = dict(before=revision-1, after=revision)
                result = compare_floors(store, args)
                self.assertEqual(result["status"], "compared")
                self.assertEqual(result["after"]["fixed_overlap_m2"], 0)
                self.assertTrue(result["counts"]["connections"] or result["counts"]["moved_doors"])
                self.assertFalse(result["counts"]["services_added"] or result["counts"]["services_removed"])
                self.assertEqual(result["after"]["clinics"], result["before"]["clinics"])
                self.assertEqual(result["after"]["reachable"], 131 if revision == 3 else 74)
                self.assertEqual(result["review"]["after"], None if revision == 3 else 2)
                self.assertTrue(result["unverified"])
                self.assertEqual(result["counts"]["resolved"], 4 if revision == 3 else 3)
                self.assertEqual(result["counts"]["new"], 0)
                self.assertEqual(result["counts"]["remaining"], 24 if revision == 3 else 13)
                self.assertEqual(result["after"]["flows"]["staff_wait"], 9 if revision == 3 else 3)
                self.assertEqual(result["after"]["flows"]["clean_pairs"], 1)
                self.assertEqual(result["review"]["before"], revision - 1)
                self.assertEqual(sum(result["moved_by_group"].values()), result["counts"]["moved_rooms"])
                self.assertLess(result["counts"]["links_added"], result["counts"]["connections"])
                if revision == 2:
                    self.assertEqual(result["deltaM"]["staff.meanM"], 1.2)
                    self.assertEqual(result["counts"]["remaining"] + result["counts"]["new"], 13)
                else:
                    self.assertIn("formal_review_pending", result["unverified"])
                    self.assertEqual(compare_floors(store, dict(before=1, after=3))["status"], "not_comparable")
                with self.assertRaises(ToolError):
                    compare_floors(store, dict(before=1, after=revision+1))
                self.assertEqual(store.read(["floor_layout"])["floor_layout"][0], revision)
                self.check_specialist_handoff(store, source, path.parent / case.split("/")[-1], revision)

    def check_specialist_handoff(self, store, source, folder, revision):
        """Branch the saved specialist decision, keeping its real work, permissions and evidence."""
        from unittest.mock import patch
        from langgraph.checkpoint.memory import InMemorySaver
        from core.runtime import Runtime
        from experiments.input_replay import snapshots
        from mediplan import graph_config, mediplan
        from test_runtime import ScriptedModel, finish

        events = [decode(line) for line in (folder / "events.jsonl").read_text("utf8").splitlines()]
        attempts = [e for e in events if e["kind"] == "model_finished"]
        role, step = ("layout", 4) if revision == 3 else ("reviewer", 2)
        state = next(s for s in snapshots(source, attempts) if s["agent"] == role and s["steps"] == step)
        action = reply(call("compare_floor_versions", dict(before=revision-1, after=revision), "diff"))
        final = (reply(call("finish", dict(status="blocked", recommendation="consider_rollback",
                 message="r4 已发布，fixed_overlap_m2=6.25，已回退 r2"), "handoff")) if revision == 3
                 else finish(text="完成改案复核，保留尚未消除的问题"))
        model = ScriptedModel(action, final)
        with patch.object(Runtime, "graph", lambda runtime, *a, **kw: runtime):
            runtime = mediplan(model, store)
        graph = runtime.graph(role, child=True, checkpointer=InMemorySaver())
        config = graph_config("branch")
        graph.update_state(config, {k: v for k, v in state.items() if not k.startswith("branch:")}, as_node="intake")
        saved = graph.invoke(None, config)
        self.assertIn("compare_floor_versions", model.requests[0][1])
        self.assertEqual(saved["evidence"][-1]["tool"], "compare_floor_versions")
        self.assertTrue(saved["evidence"][-1]["receipt"]["ok"])
        self.assertEqual(saved["work_id"], state["work_id"])
        facts = saved["handoff_details"]["facts"]
        self.assertEqual(facts["current"]["revision"], revision)
        if revision == 3:
            self.assertEqual(saved["status"], "blocked")
            self.assertEqual(saved["handoff_details"]["recommendation"], "consider_rollback")
            self.assertIsNone(facts["restored_from"])
            self.assertEqual(facts["study_revision"], 4)
            self.assertEqual(facts["measured"]["fixed_overlap_m2"], 0)
            self.assertNotIn("6.25", saved["result"])
            self.assertFalse(facts["review_current"])
        else:
            self.assertEqual(saved["status"], "completed")
            self.assertEqual(saved["completion_result"]["artifact"], {"key": "floor_review_report", "revision": 2})
            self.assertTrue(facts["review_current"])
            self.assertEqual(store.read(["floor_review_report"])["floor_review_report"][0], 2)

    def test_handoff_separates_claims_and_publication_for_every_outcome(self):
        import tempfile
        from pathlib import Path
        from agents.commission import floor_facts
        from test_stability import project
        with tempfile.TemporaryDirectory() as tmp:
            store = project(Path(tmp), "B")
            n, floor = store.read(["floor_layout"])["floor_layout"]
            binding = floor["delivery"]
            entered = dict(key="floor_layout", revision=n)
            publication = dict(agent="layout", tool="select_ground_floor", artifact=entered,
                               receipt=dict(ok=True, data=entered))
            measurement = dict(agent="layout", tool="measure_floor_layout", arguments=dict(revision=n),
                               receipt=dict(ok=True, data=dict(revision=n, geometry_sha256=binding["geometry_sha256"],
                                   assessment_sha256=binding["assessment_sha256"], eligible=True)))
            state = dict(agent="layout", completion_type="layout", completion_scope={"operation": "compose"},
                         evidence=[publication, measurement])
            for status in ("completed", "needs_input", "blocked"):
                facts = floor_facts(store, state, status)
                self.assertEqual(facts["current"], entered)
                self.assertEqual(facts["published"], [entered])
                self.assertEqual(facts["task_completed"], status == "completed")
                self.assertIsNone(facts["restored_from"])
                self.assertFalse(facts["review_current"])
                self.assertEqual(facts["measured"]["fixed_overlap_m2"], 0)
            store.commit("new floor", key="floor_layout", expected_revision=n, value=floor)
            changed = floor_facts(store, state, "blocked")
            self.assertEqual(changed["current"]["revision"], n + 1)
            self.assertEqual(changed["published"], [entered])
            self.assertIsNone(changed["measured"])

    def test_false_blocked_text_cannot_become_the_delegated_result(self):
        import tempfile
        from pathlib import Path
        from test_stability import project, run, receipts
        from test_ground_design import assign, action
        from test_runtime import ScriptedModel, finish
        with tempfile.TemporaryDirectory() as tmp:
            store = project(Path(tmp), "B")
            model = ScriptedModel(assign("layout", dict(operation="compose", organization_revision=1)),
                                  action("measure_floor_layout", revision=1),
                                  finish("blocked", "published r4, fixed_overlap_m2=6.25"), finish("blocked"))
            state = run(store, model)
            child = receipts(state)[0]["data"]
            self.assertEqual(child["status"], "blocked")
            self.assertNotIn("6.25", child["result"])
            self.assertNotIn("r4", child["result"])
            self.assertEqual(child["facts"]["current"]["revision"], 1)
            self.assertEqual(child["facts"]["measured"]["fixed_overlap_m2"], 0)
            self.assertFalse(child["facts"]["task_completed"])

    def test_evicted_pages_can_be_restored_and_a_fresh_page_resets_the_streak(self):
        import tempfile
        from pathlib import Path
        from langgraph.checkpoint.memory import InMemorySaver
        from core.runtime import Agent, Runtime
        from core.store import Store
        from mediplan import graph_config
        from test_runtime import ScriptedModel, finish
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "project.sqlite3")
            store.seed({"pages": ["A" * 5000, "B" * 5000]})
            model = ScriptedModel(*(reply(call("read_artifact", dict(key="pages", revision=1, offset=offset,
                                  limit=1), str(i))) for i, offset in enumerate([0, 1, 0, 1, 0, 1])), finish())
            role = Agent("lead", "coordinate", "lead", read_keys=("pages",))
            graph = Runtime(model, store, [role], load_prompt=lambda _: "read", history_bytes=500).graph(
                "lead", checkpointer=InMemorySaver())
            state = graph.invoke(dict(goal="compare", task_type="conversation"), graph_config("restore"))
            self.assertEqual(state["status"], "completed")
            restored = state["evidence"][2]["receipt"]
            self.assertEqual(restored["data"]["items"][0]["value"], "A" * 5000)
            self.assertTrue(restored["execution_feedback"]["restored"])
            self.assertEqual(restored["execution_feedback"]["consecutive"], 0)

    def test_projected_transport_and_each_retry_match_measured_bytes(self):
        import tempfile
        from pathlib import Path
        from core.model import ModelError
        from test_token_budget import run, used
        from test_runtime import ScriptedModel, finish
        class MeasuredModel(ScriptedModel):
            def complete(self, messages, tools, publish):
                self.sent = self.request_body(messages, tools)
                return super().complete(messages, tools, publish)

            def request_body(self, messages, tools):
                return dict(messages=messages, tools=tools, stream=True)

        with tempfile.TemporaryDirectory() as tmp:
            model = MeasuredModel(ModelError("retry", retryable=True), used(finish("blocked")))
            model.token_reservation = 20
            task = dict(goal="核实", task_type="ground_delivery", task_scope=dict(operation="design", review=True),
                        task_tokens=60)
            _, events, total = run(Path(tmp) / "project.sqlite3", model, task)
            attempts = [e for e in events if e["kind"] == "model_request"]
            self.assertEqual([e["attempt"] for e in attempts], [1, 2])
            self.assertEqual(total["attempts"], 2)
            self.assertTrue(all(e["context_bytes"] == len(encode(model.sent).encode()) for e in attempts))
            self.assertEqual(attempts[0]["historical_receipt_bytes"], 0)
            self.assertEqual(attempts[0]["request_parts"]["definitions"], len(encode(model.sent["tools"]).encode()))
            self.assertNotIn("read_artifact", model.requests[0][1])

    def test_persistent_matching_rejections_yield_a_recoverable_diagnosis(self):
        import tempfile
        from pathlib import Path
        from test_execution_efficiency import execute
        from test_runtime import ScriptedModel, finish
        with tempfile.TemporaryDirectory() as tmp:
            model = ScriptedModel(*(reply(call("read_state", {"keys": []}, str(i))) for i in range(5)), finish())
            state, _ = execute(Path(tmp), model, {"goal": "query", "task_type": "conversation"})
            self.assertEqual(state["stop_reason"], "no_progress")
            self.assertEqual(state["pause_detail"]["error_code"], "invalid_input")
            self.assertEqual(len(model.requests), 5)
