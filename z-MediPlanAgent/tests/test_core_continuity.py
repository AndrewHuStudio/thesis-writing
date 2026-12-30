
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch


from core.budget import TaskBudget
from core.continuity import pending_assignments, prepare_handoff
from core.model import encode
from core.store import Store
from core.tools import ToolError
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from core.continuity import completed_assignment
from test_requirements import BriefCheck, example_brief
from test_runtime import ToolCheck, call, runtime_for


class CoreContinuityTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "project.sqlite3"
        self.store = Store(self.path)

    def test_cumulative_budget_is_atomic_across_workers_and_reopens(self):
        state = dict(task_id="lead", work_id="shared", steps=0, turn_id="turn")
        budget = TaskBudget(self.store, 2)
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(lambda i: budget.claim(state | dict(task_id=str(i))), range(3)))
        self.assertEqual(sum(ok for ok, _ in results), 2)
        reopened = TaskBudget(Store(self.path))
        self.assertEqual(reopened.inspect(state), dict(used=2, remaining=0, limit=2))
        self.assertEqual(reopened.extend(state, 1)["remaining"], 1)
        self.assertTrue(reopened.claim(state)[0])
        self.assertIsNone(reopened.inspect(state | dict(work_id="other")))

    def test_replaying_a_checkpoint_does_not_double_charge_or_extend(self):
        budget = TaskBudget(self.store, 1)
        checkpoint = {"work_id": "synthetic", "task_id": "lead", "steps": 0, "turn_id": "original"}
        first = budget.claim(checkpoint)
        self.assertEqual(budget.claim(checkpoint), first)
        self.assertFalse(budget.claim(checkpoint | {"steps": 1})[0])
        extended = budget.extend(checkpoint, 4)
        self.assertEqual(budget.extend(checkpoint, 4), extended)
        self.assertEqual(extended, {"limit": 5, "used": 1, "remaining": 4})

    def test_explicit_continuation_inherits_only_current_notes_and_publication(self):
        draft = BriefCheck(self.store)
        draft.create(patch=example_brief())
        draft.publish(0, 1)
        child = draft.state | dict(status="limit_reached", working_context={"pending": ["Verify"]})
        scope = child["completion_scope"]
        saved = completed_assignment(child, scope, child["evidence"], ("design_brief",), resume_from=None)
        state = dict(task_id="parent", continuations={"initial": saved})
        args = dict(agent="analyst", resume_from="initial")
        self.assertEqual(draft.runtime.assignment_scope(args, state), scope)
        with self.assertRaises(ToolError):
            draft.runtime.assignment_scope(args | dict(task_scope={"operation": "revise"}), state)
        notes, evidence = prepare_handoff(self.store, state, args, ("design_brief",))
        self.assertEqual(notes["prior_notes"], child["working_context"])
        self.assertEqual([row["artifact"] for row in evidence], [dict(key="design_brief", revision=1)])
        state["continuations"]["latest"] = saved | dict(resume_from="initial")
        self.assertEqual([x["task_id"] for x in pending_assignments(state, ("analyst",))], ["latest"])
        with self.assertRaises(ToolError):
            prepare_handoff(self.store, state, args, ("design_brief",))

    def test_legacy_checkpoints_use_successful_delegate_receipts_to_find_the_current_assignment(self):
        def handoff(source, **receipt):
            return [dict(role="assistant", tool_calls=[call("delegate", {"resume_from": source})]),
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
        worker = ToolCheck(runtime_for(self.store), "analyst", read_only=True)
        saved = completed_assignment(worker.state | dict(delegation_read_only=True, status="failed"),
                                     {}, [], (), resume_from=None)
        self.assertTrue(saved["read_only"])
        worker.rejected("permission_denied", "publish_design_brief", expected_revision=0, draft_revision=1)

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

        draft = BriefCheck(self.store)
        draft.create(patch=example_brief())
        checkpoint = deepcopy(draft.state)
        with patch.object(self.store, "publish", side_effect=lose_receipt), self.assertRaises(KeyboardInterrupt):
            draft.publish(0, 1)
        self.assertEqual(self.store.read(["design_brief"])["design_brief"][0], 1)
        reopened = BriefCheck(Store(self.path))
        reopened.state = checkpoint
        reopened.publish(0, 1)
        self.assertEqual(reopened.completion()["artifact"], {"key": "design_brief", "revision": 1})
        self.assertIsNone(self.store.read_revision("design_brief", 2))
