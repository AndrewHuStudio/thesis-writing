"""A versioned workload may precede room decisions, never a complete brief."""
from copy import deepcopy

from core.validation import InvalidArguments
from test_agents_batches import grouped
from test_agents_commission import NativeTurns
from test_analyst_room_batches import room_batch
from test_core_feedback import trip
from test_core_outbound import specimen


def workload():
    args = grouped(2, 2)
    del args["rooms"]
    return args


def consultation(index):
    return room_batch(f"G{index}", "接诊", 1, "接诊", f"C{index}", positions=2)


class PartialBasis(NativeTurns):
    def setUp(self):
        self.start(specimen() | {"commission": "门诊应提供接诊、等候。"})
        self.frame = self.child("Analyst")

    def submit(self, args, tool="audit_program"):
        record = self.call(self.frame, tool, args)
        self.frame = self.current(self.frame, record)
        return record["result"], self.visible(self.frame)[0]

    def assert_unpublished(self, version):
        request = trip("W001", "C0_001") | dict(draft_version=version)
        result, ctx = self.submit(request, "publish_brief")
        self.assertEqual(result["error"], "unbalanced_program")
        self.assertEqual((ctx["versions"]["draft"], ctx["versions"]["brief"]), (version, 0))

    def test_two_pools_then_one_room_batch_at_a_time(self):
        args = workload()
        saved, ctx = self.submit(args)
        self.assertEqual(saved["published"], {"draft": 1})
        self.assertEqual(ctx["data"]["draft"]["basis"], args["basis"])
        self.assert_unpublished(1)
        first = dict(project_version=1, draft_version=1, room_batches=[consultation(0)])
        saved, ctx = self.submit(first)
        self.assertEqual(saved["published"], {"draft": 2})
        self.assertEqual(ctx["receipts"][0]["stations"], {})
        self.assertIn(dict(path="basis.departments[1].department", code="missing"), ctx["receipts"][0]["details"])
        self.assert_unpublished(2)
        saved, ctx = self.submit(first | dict(draft_version=2, room_batches=[consultation(1)]))
        self.assertEqual(saved["published"], {"draft": 3})
        self.assertEqual(ctx["receipts"][0]["stations"]["patient"], ["C0_001", "C1_001"])
        # Fulfilling the workload does not satisfy the separate waiting-room requirement.
        result, _ = self.submit(trip("C0_001", "C1_001") | dict(draft_version=3), "publish_brief")
        self.assertEqual(result["error"], "unbalanced_program")

    def test_partial_floor_allocation_remains_visible_until_filled(self):
        args = workload()
        later = args["basis"]["departments"].pop()
        saved, ctx = self.submit(args)
        self.assertEqual(saved["published"], {"draft": 1})
        receipt = ctx["receipts"][0]
        self.assertIn(dict(path="basis.daily", code="total_mismatch", difference=-64), receipt["details"])
        self.assertIn(dict(path="basis.first_peak", code="total_mismatch", difference=-8), receipt["details"])
        smaller = args["basis"]["departments"][0] | dict(daily=63)
        rejected, ctx = self.submit(dict(project_version=1, draft_version=1,
                                         basis=dict(source="核对分配", departments=[smaller])))
        self.assertEqual(rejected["error"], "unbalanced_program")
        self.assertEqual(ctx["versions"]["draft"], 1)
        waiting = room_batch("公共", "等候", 1, "等候", "W")
        result, ctx = self.submit(dict(project_version=1, draft_version=1, room_batches=[consultation(0), waiting]))
        self.assertEqual(result["published"], {"draft": 2})
        self.assertEqual(ctx["receipts"][0]["stations"], {})
        self.assert_unpublished(2)
        update = dict(project_version=1, draft_version=2, room_batches=[consultation(1)],
                      basis=dict(source=args["basis"]["source"], departments=[later]))
        saved, ctx = self.submit(update)
        self.assertEqual(saved["published"], {"draft": 3})
        draft = ctx["data"]["draft"]
        self.assertEqual(draft["basis"]["daily"], 128)
        self.assertEqual([r["id"] for r in draft["rooms"]], ["C0_001", "W001", "C1_001"])
        result, _ = self.submit(trip("W001", "C0_001") | dict(draft_version=3), "publish_brief")
        self.assertEqual(result["published"], {"brief": 1})

    def test_a_revision_cannot_reopen_a_balanced_total(self):
        args = workload()
        self.submit(args)
        pool = args["basis"]["departments"][0]
        revision = dict(project_version=1, draft_version=1, basis=dict(
            source="核对负荷", departments=[pool | dict(daily=63)]))
        result, ctx = self.submit(revision)
        self.assertEqual(result["error"], "unbalanced_program")
        self.assertEqual(ctx["data"]["draft"]["basis"], args["basis"])

    def test_invalid_workload_cannot_be_deferred_as_an_unassigned_share(self):
        args = workload()
        args["basis"]["departments"].pop()
        for row in (dict(daily=129), dict(first_peak=17), dict(hours=25), dict(hourly_per_position=3)):
            with self.subTest(row=row):
                invalid = deepcopy(args)
                invalid["basis"]["departments"][0].update(row)
                result, ctx = self.submit(invalid)
                self.assertEqual(result["error"], "unbalanced_program")
                self.assertNotIn("draft", ctx["data"])
        result, _ = self.submit(args | dict(project_version=2))
        self.assertEqual(result["error"], "stale_version")
        result, _ = self.submit(args | dict(assumptions=[]))
        self.assertEqual(result["error"], "unbalanced_program")
        del args["basis"]["source"]
        with self.assertRaises(InvalidArguments):
            self.call(self.frame, "audit_program", args)
        self.assertNotIn("draft", self.session.status()["versions"])
