"""Core budget and continuation checks through the normal versioned graph."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.budget import TaskBudget
from core.continuity import pending_assignments, prepare_handoff
from core.model import decode, encode
from core.store import Store
from core.tools import ToolError
from mediplan import continue_graph, graph_config, mediplan
from test_requirements import create, delegate, example_brief, publish
from test_runtime import ScriptedModel, call, finish, reply


class CoreContinuityTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "project.sqlite3"
        self.store = Store(self.path)
        self.config = graph_config(str(uuid4()))
        self.draft = {"goal": "Prepare this synthetic brief", "task_type": "requirements",
                      "task_scope": {"operation": "draft"}}

    def run_graph(self, model, input, **options):
        with SqliteSaver.from_conn_string(str(self.path)) as saver, tracing_context(enabled=False):
            graph = mediplan(model, self.store, checkpointer=saver, **options)
            events = list(graph.stream(input, self.config, stream_mode="custom", subgraphs=True,
                                       durability="sync", version="v1"))
            return graph.get_state(self.config), [row for _, row in events]

    @staticmethod
    def receipts(snapshot, tool):
        return [data for row in snapshot.values["messages"] if row["role"] == "tool"
                and (data := decode(row["content"]))["tool"] == tool]

    def test_parallel_workers_share_a_cumulative_budget_and_resume_with_authorization(self):
        assignments = [{"agent": "analyst", "assignment": key, "task_scope": {"operation": "area", "schedules": [key]}}
                       for key in ("area_schedule", "area_alternative")]
        model = ScriptedModel(reply(call("delegate_parallel", {"assignments": assignments})),
                              finish("blocked"), finish())
        snapshot, _ = self.run_graph(model, {"goal": "Compare these schedules", "task_type": "conversation",
                                             "task_budget": 2})
        self.assertEqual(snapshot.values["stop_reason"], "task_budget")
        result, = self.receipts(snapshot, "delegate_parallel")
        self.assertEqual(sorted(row["stop_reason"] for row in result["data"]["assignments"]),
                         ["blocked", "task_budget"])
        self.assertEqual(len(model.requests), 2)
        self.assertEqual(TaskBudget(self.store).inspect(snapshot.values), {"limit": 2, "used": 2, "remaining": 0})
        self.assertEqual(continue_graph(snapshot, None), (False, None))
        with self.assertRaisesRegex(ValueError, "Positive|positive"):
            continue_graph(snapshot, None, additional_steps=0)
        _, continuation = continue_graph(snapshot, None, additional_steps=1)
        resumed, events = self.run_graph(model, continuation)
        self.assertEqual(resumed.values["status"], "completed")
        self.assertEqual(resumed.values["work_id"], snapshot.values["work_id"])
        contract = decode(model.requests[-1][0][0]["content"].split("Current task completion standard: ", 1)[1])
        self.assertEqual(contract["budget"]["task"], {"limit": 3, "used": 2, "remaining": 1})
        self.assertEqual(TaskBudget(self.store).inspect(resumed.values), {"limit": 3, "used": 3, "remaining": 0})
        self.assertTrue(any(row["kind"] == "task_budget_extended" for row in events))
        next_work, _ = self.run_graph(ScriptedModel(finish()), {"goal": "New work", "task_type": "conversation"})
        self.assertNotEqual(next_work.values["work_id"], resumed.values["work_id"])
        self.assertEqual(TaskBudget(self.store).inspect(next_work.values), {"limit": 300, "used": 1, "remaining": 299})

    def test_replaying_a_checkpoint_does_not_double_charge_or_extend(self):
        budget = TaskBudget(self.store, 1)
        checkpoint = {"work_id": "synthetic", "task_id": "lead", "steps": 0, "turn_id": "original"}
        first = budget.claim(checkpoint)
        self.assertEqual(budget.claim(checkpoint), first)
        self.assertFalse(budget.claim(checkpoint | {"steps": 1})[0])
        extended = budget.extend(checkpoint, 4)
        self.assertEqual(budget.extend(checkpoint, 4), extended)
        self.assertEqual(extended, {"limit": 5, "used": 1, "remaining": 4})

    def test_explicit_continuation_inherits_notes_and_current_publication(self):
        scope_conflict = {"operation": "revise"}
        self.draft["goal"] = "An explicit confirmed requirement from the user."
        pending = "Return the recorded publication after verification."

        def retry(override=False):
            def tool(_):
                history = model.requests[-1][0]
                source = next(decode(row["content"])["data"]["task_id"] for row in history
                              if row["role"] == "tool" and decode(row["content"])["ok"]
                              and decode(row["content"])["tool"] == "delegate")
                args = {"agent": "analyst", "assignment": "Continue the previous assignment", "resume_from": source}
                return reply(call("delegate", args | {"task_scope": scope_conflict} if override else args))
            return tool

        model = ScriptedModel(reply(call("record_context", {"confirmed_requirements": [self.draft["goal"]]})),
                              delegate("draft"), create(0, 0, example_brief()), publish(0, 1),
                              reply(call("record_context", {"pending": [pending]})),
                              retry(True), retry(), finish(), retry(), finish(), finish())
        snapshot, events = self.run_graph(model, self.draft, agent_step_budgets={"analyst": 3})
        original, invalid, continued, repeated = self.receipts(snapshot, "delegate")
        self.assertEqual(original["data"]["stop_reason"], "role_budget")
        self.assertEqual(original["data"]["role_budget"], {"used": 3, "limit": 3})
        self.assertEqual(invalid["error"]["code"], "invalid_continuation")
        self.assertEqual(continued["data"]["status"], "completed")
        self.assertEqual((repeated.get("error") or {}).get("code"), "invalid_continuation")
        self.assertEqual(snapshot.values["status"], "completed")
        self.assertEqual(self.store.read(["design_brief"])["design_brief"][0], 1)
        request = model.requests[-3][0][0]["content"]
        self.assertIn(self.draft["goal"], request)
        self.assertIn(pending, request)
        self.assertIn(original["data"]["task_id"], request)
        continuing = [row for row in events if row["kind"] == "delegated"
                      and row.get("resume_from") == original["data"]["task_id"]]
        self.assertEqual([row["child_id"] for row in continuing], [continued["data"]["task_id"]])
        self.assertIn(original["data"]["task_id"], snapshot.values["continuations"])
        contract = decode(model.requests[-2][0][0]["content"].split("Current task completion standard: ", 1)[1])
        self.assertFalse(contract.get("resumable_assignments"))

    def test_paused_continuation_exposes_only_the_latest_assignment(self):
        def resume_latest(_):
            request = model.requests[-1][0][0]["content"]
            contract = decode(request.split("Current task completion standard: ", 1)[1])
            pending, = contract["resumable_assignments"]
            return reply(call("delegate", {"agent": "analyst", "assignment": "Continue paused work",
                                           "resume_from": pending["task_id"]}))

        record = reply(call("record_context", {"pending": ["Return the recorded publication"]}))
        model = ScriptedModel(delegate("draft"), create(0, 0, example_brief()), publish(0, 1), record,
                              resume_latest, record, record, record, resume_latest, finish(), finish())
        snapshot, events = self.run_graph(model, self.draft, agent_step_budgets={"analyst": 3})
        original, paused, completed = self.receipts(snapshot, "delegate")
        self.assertEqual([row["data"]["status"] for row in (original, paused, completed)],
                         ["limit_reached", "limit_reached", "completed"])
        self.assertEqual([row["resume_from"] for row in events if row["kind"] == "delegated"][1:],
                         [original["data"]["task_id"], paused["data"]["task_id"]])
        self.assertEqual(self.store.read(["design_brief"])["design_brief"][0], 1)

    def test_legacy_checkpoints_use_successful_delegate_receipts_to_find_the_current_assignment(self):
        def handoff(source, **receipt):
            return [reply(call("delegate", {"resume_from": source})),
                    {"role": "tool", "tool_call_id": "call_1",
                     "content": encode({"tool": "delegate", "call_id": "call_1", **receipt})}]

        paused = {"agent": "analyst", "status": "limit_reached", "notes": {}, "references": [], "publications": []}
        state = {"task_id": "parent", "task_start": 2,
                 "continuations": {key: paused for key in ("original", "latest", "unrelated")},
                 "messages": [*handoff("unrelated", ok=True, data={"task_id": "latest"}),
                              *handoff("original", ok=True, data={"task_id": "latest"}),
                              *handoff("latest", ok=False, error={"code": "invalid_continuation"})]}
        self.assertEqual({row["task_id"] for row in pending_assignments(state, ("analyst",))}, {"latest", "unrelated"})
        with self.assertRaisesRegex(ToolError, "unfinished assignment"):
            prepare_handoff(self.store, state, {"agent": "analyst", "resume_from": "original"}, ())
        context, _ = prepare_handoff(self.store, state, {"agent": "analyst", "resume_from": "latest"}, ())
        self.assertEqual(context["resume_from"], "latest")

    def test_continuing_a_parallel_assignment_keeps_its_read_only_permissions(self):
        assignments = [{"agent": "analyst", "assignment": key, "task_scope": {"operation": "area", "schedules": [key]}}
                       for key in ("area_schedule", "area_alternative")]

        def resume_branch(_):
            prior = decode(model.requests[-1][0][-1]["content"])["data"]["assignments"][0]
            return reply(call("delegate", {"agent": "analyst", "assignment": "Continue that branch",
                                           "resume_from": prior["task_id"]}))

        model = ScriptedModel(reply(call("delegate_parallel", {"assignments": assignments})),
                              finish("blocked"), finish("blocked"), resume_branch,
                              reply(call("publish_design_brief", {"expected_revision": 0,
                                                                 "sources": {"area_schedule": 1}})),
                              finish("blocked"), finish())
        _, events = self.run_graph(model, {"goal": "Review both schedules", "task_type": "conversation"})
        publish_attempt, = [row["receipt"] for row in events
                            if row.get("receipt", {}).get("tool") == "publish_design_brief"]
        self.assertEqual(publish_attempt["error"]["code"], "permission_denied")

    def test_changed_or_unauthorized_artifacts_cannot_supply_inherited_publication(self):
        self.store.seed({"visible": {"label": "old"}, "private": {"label": "restricted"}})
        self.store.commit("new-visible", key="visible", expected_revision=1, value={"label": "new"})
        refs = [{"key": "visible", "revision": 1}, {"key": "private", "revision": 1}]
        active = {"task_id": "parent", "continuations": {"prior": {"agent": "analyst", "status": "failed",
                   "notes": {}, "references": refs, "publications": [{"artifact": row} for row in refs]}}}
        context, publications = prepare_handoff(self.store, active, {"agent": "analyst", "resume_from": "prior"}, ("visible",))
        self.assertEqual(context["changed_artifacts"], [refs[0] | {"current_revision": 2, "stale": False}])
        self.assertNotIn("artifacts", context)
        self.assertNotIn("private", str(context))
        self.assertEqual(publications, [])

    def test_interrupt_between_commit_and_receipt_replays_the_same_publication(self):
        original_publish = self.store.publish

        def lose_receipt(*args, **kwargs):
            ref = original_publish(*args, **kwargs)
            if kwargs["key"] == "design_brief":
                self.assertEqual(ref["revision"], 1)
                raise KeyboardInterrupt
            return ref

        with patch.object(self.store, "publish", side_effect=lose_receipt), self.assertRaises(KeyboardInterrupt):
            self.run_graph(ScriptedModel(delegate("draft"), create(0, 0, example_brief()), publish(0, 1)), self.draft)
        self.assertEqual(self.store.read(["design_brief"])["design_brief"][0], 1)
        with SqliteSaver.from_conn_string(str(self.path)) as saver:
            snapshot = mediplan(None, Store(self.path), checkpointer=saver).get_state(self.config)
        ready, input = continue_graph(snapshot, None)
        self.assertTrue(ready)
        resumed, _ = self.run_graph(ScriptedModel(finish(), finish()), input)
        self.assertEqual(resumed.values["status"], "completed")
        self.assertEqual(resumed.values["completion_result"]["artifact"], {"key": "design_brief", "revision": 1})
        self.assertEqual(self.store.read(["design_brief"])["design_brief"][0], 1)
