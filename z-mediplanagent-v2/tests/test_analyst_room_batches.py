"""Short Analyst inputs still produce ordinary versioned rooms for Topology."""
from copy import deepcopy

from app.launch import launch
from core.authority import design_review
from core.disclosure import policies
from core.engine import catalog
from core.validation import InvalidArguments
from test_agents_commission import NativeTurns
from test_commission_tables import SCENES, USES
from test_core_feedback import capacity, trip
from test_source_view import survey


def room_batch(department, function, count, source, id_prefix, *, positions=0, access=None, **fields):
    return dict(department=department, function=function, count=count, source=source, id_prefix=id_prefix,
                min_area=12, max_area=18, positions=positions, access=access or ["patient"]) | fields


def first_batch():
    initial = capacity(2)
    del initial["rooms"]
    return initial | dict(room_batches=[room_batch("诊疗", "接诊", 2, "接诊", "C", positions=1,
                                                group="门诊", access=["patient", "staff"])])


def waiting_batch():
    return dict(project_version=1, draft_version=1, room_batches=[room_batch("公共", "等候", 1, "等候", "W")])


class RoomBatches(NativeTurns):
    def setUp(self):
        project = survey("\n".join([USES, SCENES]))
        preview = launch("check", {"project": project}, design=True)["scope_preview"]["project_view"]
        self.start(project)
        _, self.access = design_review(catalog(self.roles), project_view=preview)
        self.wires = policies(self.roles, self.prompts, self.access, project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        self.frame = self.child("Analyst")

    def submit(self, args, name="audit_program"):
        record = self.call(self.frame, name, args)
        self.frame = self.current(self.frame, record)
        ctx = self.visible(self.frame)[0]
        return record["result"], ctx

    def test_short_batches_reach_topology_with_room_ids_and_provenance(self):
        _, ctx = self.submit({"proposals": []}, "plan_demand")
        refs = ctx["receipts"][0]["planning"]
        self.assertEqual([r["name"] for r in refs["functions"]], ["接诊", "等候"])
        first = first_batch()
        before = deepcopy(first)
        result, ctx = self.submit(first)
        self.assertEqual(result["published"], {"draft": 1})
        self.assertEqual(first, before)
        draft = ctx["data"]["draft"]
        self.assertEqual(draft["unlisted_functions"], refs["functions"][1:])
        self.assertEqual([r["id"] for r in draft["rooms"]], ["C001", "C002"])
        self.assertEqual([r["positions"] for r in draft["rooms"]], [1, 1])
        self.assertNotIn("room_batches", draft)
        self.assertEqual(draft["basis"]["scope"], [dict(department="诊疗", function="接诊", source="接诊", count=2)])
        self.assertEqual(draft["room_shortfalls"], [])
        result, ctx = self.submit(waiting_batch())
        self.assertEqual(result["published"], {"draft": 2})
        updated = ctx["data"]["draft"]
        self.assertEqual(updated["unlisted_functions"], [])
        self.assertEqual(updated["rooms"][:2], draft["rooms"])
        self.assertEqual(updated["rooms"][2]["id"], "W001")
        release = trip("W001", "C001")
        release["draft_version"] = 2
        release["journeys"][0]["scenario_source"] = refs["scenarios"][0]["source"]
        result, _ = self.submit(release, "publish_brief")
        self.assertEqual(result["published"], {"brief": 1})
        handoff = self.session.reads.finish("Analyst", self.frame.task_id)
        self.parent = self.current(self.parent, dict(name="delegate", result=handoff))
        lead, _ = self.visible(self.parent)
        self.assertNotIn("room_shortfalls", lead["data"]["brief"])
        context, tools = self.visible(self.child("Topology"))
        brief = context["data"]["brief"]
        self.assertEqual(brief["rooms"], updated["rooms"])
        self.assertEqual(brief["basis"]["scope"], updated["basis"]["scope"])
        self.assertEqual(brief["journeys"], release["journeys"])
        self.assertNotIn("room_shortfalls", brief)
        self.assertIn("predict_access", tools)

    def test_shortfall_can_be_filled_without_repeating_the_scope(self):
        first = first_batch()
        first["basis"]["scope"] = [dict(department="诊疗", function="接诊", count=3, source="接诊")]
        _, ctx = self.submit(first)
        self.assertEqual(ctx["data"]["draft"]["room_shortfalls"], [dict(scope_index=0, missing=1)])
        self.assertEqual(ctx["receipts"][0]["stations"], {})
        result, ctx = self.submit(dict(project_version=1, draft_version=1,
                                       room_batches=[room_batch("诊疗", "接诊", 1, "接诊", "D", positions=1)]))
        self.assertEqual(result["published"], {"draft": 2})
        self.assertEqual(ctx["data"]["draft"]["room_shortfalls"], [])

    def test_stale_evidence_and_collisions_leave_the_draft_unchanged(self):
        self.submit(first_batch())
        bad = waiting_batch()
        bad["room_batches"][0]["id_prefix"] = "C"
        result, ctx = self.submit(bad)
        self.assertEqual(result["published"], {})
        self.assertEqual(ctx["receipts"][0]["details"], [dict(path="room_batches[0].id_prefix", code="duplicate")])
        bad = waiting_batch()
        bad["room_batches"][0]["source"] = "接诊"
        result, ctx = self.submit(bad)
        self.assertEqual(result["error"], "unbalanced_program")
        self.assertEqual(ctx["receipts"][0]["issues"], ["source_function_mismatch"])
        self.assertEqual(len(ctx["data"]["draft"]["rooms"]), 2)
        self.submit(waiting_batch())
        result, ctx = self.submit(waiting_batch())
        self.assertEqual(result["error"], "stale_version")
        self.assertEqual(ctx["versions"]["draft"], 2)

    def test_unversioned_batch_cannot_change_an_empty_draft_but_exact_replay_is_safe(self):
        first = first_batch()
        first["basis"]["scope"] = [dict(department="诊疗", function="接诊", count=2, source="接诊")]
        terms = {k: v for k, v in first.items() if k != "room_batches"}
        self.submit(terms)
        result, ctx = self.submit(first)
        self.assertEqual(result["error"], "stale_version")
        self.assertEqual(ctx["data"]["draft"]["rooms"], [])
        self.submit(first | {"draft_version": 1})
        repeated, ctx = self.submit(first)
        self.assertIsNone(repeated["error"])
        self.assertEqual(repeated["published"], {})
        self.assertEqual(ctx["versions"]["draft"], 2)

    def test_structured_batch_errors_only_return_authorized_fields(self):
        for change, field, code in (
                (dict(count=2.0), "count", "numeric_range"),
                (dict(min_area=21), "max_area", "inverted_area"),
                (dict(access=["patient", "patient"]), "access", "duplicate_access")):
            with self.subTest(change=change):
                first = first_batch()
                first["room_batches"][0].update(change)
                result, ctx = self.submit(first)
                self.assertEqual(result["published"], {})
                self.assertEqual(ctx["receipts"][0]["details"],
                                 [dict(path=f"room_batches[0].{field}", code=code)])
                self.assertNotIn("draft", ctx["data"])

    def test_a_single_batch_at_the_limit_is_visible_and_later_batches_still_work(self):
        first = first_batch()
        first["room_batches"][0]["count"] = 256
        _, ctx = self.submit(first)
        self.assertEqual(ctx["data"]["draft"]["rooms"][-1]["id"], "C256")
        _, ctx = self.submit(waiting_batch())
        self.assertEqual(len(ctx["data"]["draft"]["rooms"]), 257)

    def test_numeric_prefix_and_room_label_do_not_merge_with_the_new_ordinal(self):
        first = first_batch()
        first["room_batches"][0].update(id_prefix="A1234", name="诊疗单元123456")
        _, ctx = self.submit(first)
        rows = ctx["data"]["draft"]["rooms"]
        self.assertEqual([(r["id"], r["name"]) for r in rows],
                         [("A1234_001", "诊疗单元123456（1）"), ("A1234_002", "诊疗单元123456（2）")])

    def test_ambiguous_or_unbounded_expansions_are_rejected(self):
        for update in (dict(rooms=[]), {"room_batches": [room_batch("诊疗", "接诊", 0, "接诊", "R")]},
                       {"room_batches": [room_batch("诊疗", "接诊", 257, "接诊", "R")]}):
            with self.subTest(update=update), self.assertRaises(InvalidArguments):
                self.submit(first_batch() | update)
        first = first_batch()
        first["room_batches"] = [room_batch("诊疗", "接诊", 130, "接诊", "R"),
                                  room_batch("公共", "等候", 130, "等候", "W")]
        result, ctx = self.submit(first)
        self.assertEqual(result["published"], {})
        self.assertEqual(ctx["receipts"][0]["details"], [dict(path="room_batches[1].count", code="numeric_range")])
