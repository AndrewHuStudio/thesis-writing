"""Native validation, projections and pre-transport debits. No generated model messages."""
from copy import deepcopy
from threading import RLock

from core import runtime
from core.authority import Permissions
from core.data import Denied, decode, encode, fingerprint
from core.disclosure import policies
from core.host import MODEL
from core.provider import body, reserve_request
from core.validation import InvalidArguments
from test_agents_batches import staged
from test_agents_commission import NativeTurns
from test_agents_program import program
from test_core_outbound import specimen


def capacity(count):
    args = program() | {"project_version": 1}
    args["rooms"][0]["positions"] = count
    return args


def trip(*stops):
    return dict(draft_version=1, journeys=[dict(id="visit", actor="patient", stops=list(stops))])


class FeedbackTurns(NativeTurns):
    def setUp(self):
        self.start(specimen() | {"commission": "门诊应提供接诊、等候。"})
        self.first = self.child("Analyst")

    def reserve(self, frame):
        seq = self.session.status()["attempts"] + 1
        return reserve_request(self.session, frame.role, fingerprint(seq), self.raw(frame))

    def advance(self, frame, args, name="audit_program"):
        seq = self.reserve(frame)
        record = self.call(frame, name, args, sequence=seq)
        return self.current(frame, record)

    def summary(self, frame):
        return self.visible(frame)[0]["receipts"][0]

    def test_same_failed_program_with_or_without_read_then_valid_correction(self):
        args = capacity(1)
        args["basis"]["daily"] += 1
        args["assumptions"] = []
        bad = self.advance(self.first, args)
        original = self.summary(bad)
        self.assertEqual(set(original["issues"]), {"hourly_shortage", "daily_shortage", "total_mismatch",
                                                  "missing_evidence"})
        read = self.advance(bad, {}, "read_commission")
        view, tools = self.visible(read)
        self.assertEqual(view["receipts"][0]["status"], "ok")
        self.assertNotIn("read_commission", tools)
        self.assertEqual(view["receipts"][1:], [original])
        self.assertEqual(view["versions"]["draft"], 0)
        self.assertEqual(set(view["data"]), {"project"})
        done = self.advance(read, capacity(2))
        records = self.visible(done)[0]["receipts"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["published"], {"draft": 1})
        self.assertNotIn("details", records[0])

    def test_many_invalid_stops_remain_bounded_after_read_and_are_replaced(self):
        draft = self.advance(self.first, capacity(2))
        failed = self.advance(draft, trip(*["not_visible"] * 11), "publish_brief")
        original = self.summary(failed)
        self.assertEqual((original["remaining"], len(original["details"])), (11, 8))
        read = self.advance(failed, {}, "read_commission")
        self.assertEqual(self.visible(read)[0]["receipts"][1:], [original])
        self.assertNotIn(b"not_visible", self.raw(read))
        new = self.advance(read, trip("r", "invalid"), "publish_brief")
        errors = [r for r in self.visible(new)[0]["receipts"] if "category" in r]
        self.assertEqual([e["remaining"] for e in errors], [1])
        saved = self.advance(new, trip("l", "r"), "publish_brief")
        self.assertEqual(self.summary(saved)["published"], {"brief": 1})

    def test_unchanged_error_after_read_is_not_another_debit(self):
        bad = self.advance(self.first, capacity(1))
        read = self.advance(bad, {}, "read_commission")
        same = self.advance(read, capacity(1))
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.reserve(same)
        end = self.db.read_terminal("local")
        self.assertEqual((end["attempts"], end["stop"]["same_as"], end["stop"]["refused_sequence"]),
                         (3, 3, 4))

    def test_changed_error_after_read_then_cycle_stops(self):
        bad = self.advance(self.first, capacity(1))
        read = self.advance(bad, {}, "read_commission")
        changed = self.advance(read, capacity(0))
        self.assertEqual([d["shortfall"] for d in self.summary(changed)["details"]], [64, 8])
        again = self.advance(changed, capacity(1))
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.reserve(again)
        end = self.db.read_terminal("local")
        self.assertEqual((end["attempts"], end["stop"]["same_as"]), (4, 3))

    def test_interleaved_validation_keeps_only_approved_business_projection(self):
        bad = self.advance(self.first, capacity(1))
        original = self.summary(bad)
        read = self.advance(bad, {}, "read_commission")
        correction = runtime.ArgumentCorrection()
        seq = self.reserve(read)
        schemas = self.visible(read)[1]
        args = capacity(2)
        del args["rooms"][0]["positions"]
        failure = runtime.validate_action("audit_program", args, schemas, self.access, read.role, read.task_id)
        correction.accept(failure)
        self.session.record(seq, outcome="validation", reason="invalid_arguments")
        retry = self.current(read, *decode(read.messages[1]["content"])["receipts"], feedback=correction.pending)
        context, tools = self.visible(retry)
        self.assertEqual(context["receipts"][1:], [original])
        self.assertNotIn("read_commission", tools)
        self.assertEqual(context["validation"]["issues"], [{"path": "rooms[0].positions", "kind": "required"}])
        correction.accept(None)
        done = self.advance(retry, capacity(2))
        self.assertEqual(self.summary(done)["published"], {"draft": 1})
        self.assertNotIn("validation", self.visible(done)[0])
        with self.assertRaises(InvalidArguments):
            correction.accept(failure)

    def test_read_does_not_reauthorize_replay_tampering_or_transfer(self):
        record = self.call(self.first, "audit_program", capacity(1))
        bad = self.current(self.first, record)
        original = self.summary(bad)
        read = self.call(bad, "read_commission", {})
        current = self.current(bad, read)
        self.assertEqual(self.visible(current)[0]["receipts"][1:], [original])
        for frame in (self.child("Analyst"), self.parent, self.child("Topology", commission_review=True)):
            with self.assertRaises(Denied):
                self.raw(self.current(frame, read))
        for injected in (record, original):
            with self.assertRaises(Denied):
                self.raw(self.current(bad, read, injected))
        altered = deepcopy(read)
        altered["result"]["revision"] += 1
        with self.assertRaises(Denied):
            self.raw(self.current(bad, altered))
        changed = decode(current.messages[1]["content"])
        changed["versions"]["brief"] += 1
        with self.assertRaises(Denied):
            body(MODEL, runtime.first_messages(self.prompts["Analyst"], changed), current.definitions,
                 policy=self.wires["Analyst"])
        self.assertEqual(self.visible(current)[0]["receipts"][1:], [original])
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_version_change_from_another_task_invalidates_pending_feedback(self):
        other = self.child("Analyst")
        bad = self.advance(self.first, capacity(1))
        self.assertEqual(self.summary(bad)["remaining"], 2)
        self.call(other, "audit_program", capacity(2))
        fresh = self.current(bad)
        self.assertEqual(self.visible(fresh)[0]["versions"]["draft"], 1)
        read = self.advance(fresh, {}, "read_commission")
        receipts = self.visible(read)[0]["receipts"]
        self.assertEqual([r["name"] for r in receipts], ["read_commission"])
        with self.assertRaises(Denied):
            self.raw(bad)

    def test_downgrade_and_task_end_do_not_restore_an_old_summary(self):
        bad = self.advance(self.first, capacity(1))
        read = self.advance(bad, {}, "read_commission")
        self.assertEqual(len(self.visible(read)[0]["receipts"]), 2)
        reduced = Permissions(self.access.tools, False, "role_context_and_tools")
        wire = policies(self.roles, self.prompts, reduced, self.project, reads=self.session.reads)["Analyst"]
        raw = body(MODEL, read.messages, read.definitions, policy=wire)
        self.assertEqual([r["name"] for r in decode(decode(raw)["messages"][1]["content"])["receipts"]],
                         ["read_commission"])
        with self.assertRaises(Denied):
            self.raw(read)
        self.assertNotIn("read_commission", self.visible(self.current(read))[1])
        fresh = self.child("Analyst")
        record = self.call(fresh, "audit_program", capacity(1))
        failed = self.current(fresh, record)
        self.assertEqual(self.summary(failed)["remaining"], 2)
        self.session.reads.finish(fresh.role, fresh.task_id)
        with self.assertRaises(Denied):
            self.raw(failed)

    def test_position_change_survives_projection_but_cycle_stops_before_debit(self):
        zero = self.advance(self.first, capacity(0))
        original = self.raw(zero)
        one = self.advance(zero, capacity(1))
        self.assertNotEqual(original, self.raw(one))
        self.assertEqual([d["shortfall"] for d in self.summary(one)["details"]], [32, 4])
        repeated = self.advance(one, capacity(0))
        self.assertEqual(original, self.raw(repeated))
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.reserve(repeated)
        end = self.db.read_terminal("local")
        self.assertEqual((end["attempts"], end["terminal"]), (3, "blocked"))
        self.assertEqual((end["stop"]["same_as"], end["stop"]["refused_sequence"]), (2, 4))

    def test_repaired_stop_changes_remaining_then_complete_brief(self):
        draft = self.advance(self.first, capacity(2))
        two = self.advance(draft, trip("bad1", "bad2"), "publish_brief")
        original = self.raw(two)
        self.assertEqual(self.summary(two)["remaining"], 2)
        one = self.advance(two, trip("l", "bad2"), "publish_brief")
        self.assertNotEqual(original, self.raw(one))
        self.assertEqual(self.summary(one)["remaining"], 1)
        self.assertEqual(self.summary(one)["details"],
                         [dict(path="journeys[0].stops[1]", code="unavailable_station")])
        self.assertNotIn(b"bad2", self.raw(one))
        done = self.advance(one, trip("l", "r"), "publish_brief")
        self.assertEqual(self.summary(done)["published"], {"brief": 1})
        self.assertNotIn("details", self.summary(done))

    def test_second_argument_failure_after_success_seals_without_another_request(self):
        correction = runtime.ArgumentCorrection()

        def check(frame, name, args, seq):
            schemas = self.visible(frame)[1]
            failure = runtime.validate_action(name, args, schemas, self.access, frame.role, frame.task_id)
            correction.accept(failure)
            if failure:
                self.session.record(seq, outcome="validation", reason="invalid_arguments")

        seq = self.reserve(self.first)
        check(self.first, "audit_program", {}, seq)
        retry = self.current(self.first, feedback=correction.pending)
        self.assertIn("validation", self.visible(retry)[0])
        seq = self.reserve(retry)
        check(retry, "read_commission", {}, seq)
        read = self.call(retry, "read_commission", {}, sequence=seq)
        after = self.current(retry, read, feedback=correction.pending)
        self.assertNotIn("validation", self.visible(after)[0])
        seq = self.reserve(after)
        with self.assertRaises(InvalidArguments):
            with runtime.guarded_turn(self.session, RLock()), runtime.processing(self.session, seq):
                check(after, "audit_program", {"project_version": 0}, seq)
        end = self.db.read_terminal("local")
        self.assertEqual((end["attempts"], end["terminal"]), (3, "blocked"))
        self.assertEqual([s["outcome"] for s in end["steps"]], ["validation", "read_only", "failed"])
        self.assertEqual(end["steps"][-1]["reason"], "invalid_arguments")

    def test_business_rejection_does_not_consume_the_one_argument_correction(self):
        correction = runtime.ArgumentCorrection()
        bad = self.advance(self.first, capacity(1))
        args = capacity(2)
        del args["rooms"][0]["positions"]
        schemas = self.visible(bad)[1]
        seq = self.reserve(bad)
        failure = runtime.validate_action("audit_program", args, schemas, self.access, bad.role, bad.task_id)
        correction.accept(failure)
        self.session.record(seq, outcome="validation", reason="invalid_arguments")
        retry = self.current(bad, *decode(bad.messages[1]["content"])["receipts"], feedback=correction.pending)
        view = self.visible(retry)[0]
        self.assertEqual(view["validation"]["issues"], [{"path": "rooms[0].positions", "kind": "required"}])
        self.assertEqual(view["receipts"][0]["remaining"], 2)
        correction.accept(runtime.validate_action("audit_program", capacity(2), schemas, self.access,
                                                  retry.role, retry.task_id))
        saved = self.advance(retry, capacity(2))
        self.assertEqual(self.summary(saved)["published"], {"draft": 1})
        self.assertIsNone(correction.pending)
        self.assertEqual(self.session.status()["attempts"], 3)

    def test_staged_success_and_denied_publication_share_only_current_gaps(self):
        args, rooms = staged()
        first = self.advance(self.first, args)
        scope = [dict(path=f"basis.scope[{i}].count", code="total_mismatch", difference=-1)
                 for i in (0, 1)]
        summary = self.summary(first)
        self.assertEqual(summary["published"], {"draft": 1})
        self.assertEqual([d for d in summary["details"] if d["code"] == "total_mismatch"], scope)
        self.assertNotIn("audit", self.visible(first)[0]["data"]["draft"])
        self.assertNotIn("category", summary)
        partial = self.advance(first, dict(project_version=1, draft_version=1, rooms=rooms[:1]))
        summary = self.summary(partial)
        self.assertEqual(summary["published"], {"draft": 2})
        self.assertEqual((summary["stations"], summary["remaining"], summary["details"]), ({}, 1, scope[1:]))
        for tool, request in (("journey_stations", dict(draft_version=2)),
                              ("publish_brief", trip("l", "r") | {"draft_version": 2})):
            partial = self.advance(partial, request, tool)
            error = self.summary(partial)
            self.assertEqual((error["published"], error["category"]), ({}, "unbalanced_program"))
            self.assertEqual((error["remaining"], error["details"]), (1, scope[1:]))
            self.assertEqual(self.visible(partial)[0]["versions"]["brief"], 0)
        full = self.advance(partial, dict(project_version=1, draft_version=2, rooms=rooms[1:]))
        self.assertEqual(self.summary(full)["published"], {"draft": 3})
        self.assertNotIn("details", self.summary(full))
        self.assertEqual(self.summary(full)["stations"]["patient"], ["r", "l"])

    def test_same_error_count_different_index_then_different_identifier(self):
        draft = self.advance(self.first, capacity(2))
        earlier = self.advance(draft, trip("unknown", "r"), "publish_brief")
        self.assertEqual(self.summary(earlier)["details"][0]["path"], "journeys[0].stops[0]")
        later = self.advance(earlier, trip("r", "unknown"), "publish_brief")
        self.assertEqual(self.summary(later)["details"][0]["path"], "journeys[0].stops[1]")
        renamed = self.advance(later, trip("r", "another"), "publish_brief")
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.reserve(renamed)
        self.assertEqual(self.db.read_terminal("local")["attempts"], 4)

    def test_insignificant_noise_and_changed_local_text_do_not_advance(self):
        first = self.advance(self.first, capacity(1))
        other = capacity(1)
        other["basis"]["source"] = "另一个依据"
        other["basis"]["departments"][0]["other_peak"] = 0.000001
        second = self.advance(first, other)
        self.assertNotIn("另一个依据", self.raw(second).decode())
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.reserve(second)
        self.assertEqual(self.db.read_terminal("local")["attempts"], 2)

    def test_receipt_must_be_native_current_and_bound_to_the_requesting_task(self):
        record = self.call(self.first, "audit_program", capacity(1))
        valid = self.current(self.first, record)
        brief = self.summary(valid)
        self.assertEqual(brief["remaining"], 2)
        for field in ("owner", "department", "rooms", "required_positions", "expected", "actual", "basis"):
            self.assertNotIn(f'"{field}":', encode(brief).decode())
        for frame in (self.child("Analyst"), self.parent, self.child("Topology", commission_review=True)):
            with self.assertRaises(Denied):
                self.raw(self.current(frame, record))
        for change in (dict(path="secret.token"), dict(path="basis.free"), dict(code="anything"),
                       dict(shortfall="text"), dict(shortfall=5), dict(extra="x"), dict(owner="Lead")):
            altered = deepcopy(record)
            altered["result"]["output"]["issues"][0].update(change)
            with self.assertRaises(Denied):
                self.raw(self.current(self.first, altered))
        context = decode(valid.messages[1]["content"])
        context["versions"]["draft"] += 1
        with self.assertRaises(Denied):
            body(MODEL, runtime.first_messages(self.prompts["Analyst"], context), valid.definitions,
                 policy=self.wires["Analyst"])
        self.call(self.first, "read_commission", {})
        with self.assertRaises(Denied):
            self.raw(self.current(self.first, record))
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_no_diagnostic_authority_keeps_codes_only_and_refuses_validation(self):
        failed = self.advance(self.first, capacity(1))
        minimal = Permissions(self.access.tools, False, "role_context_and_tools")
        wire = policies(self.roles, self.prompts, minimal, self.project, reads=self.session.reads)["Analyst"]
        raw = body(MODEL, failed.messages, failed.definitions, policy=wire)
        receipt, = decode(decode(raw)["messages"][1]["content"])["receipts"]
        self.assertEqual(set(receipt), {"name", "revision", "published", "category", "issues"})
        with self.assertRaises(InvalidArguments):
            runtime.validate_action("audit_program", {}, wire.schemas, minimal, "Analyst", failed.task_id)
        self.assertEqual(self.session.status()["attempts"], 1)

    def test_partial_success_never_discloses_audit_under_reduced_permissions(self):
        args, _ = staged()
        partial = self.advance(self.first, args)
        minimal = Permissions(self.access.tools, False, "role_context_and_tools")
        wire = policies(self.roles, self.prompts, minimal, self.project, reads=self.session.reads)["Analyst"]
        raw = body(MODEL, partial.messages, partial.definitions, policy=wire)
        context = decode(decode(raw)["messages"][1]["content"])
        self.assertEqual(set(context["receipts"][0]), {"name", "revision", "published", "stations"})
        self.assertNotIn("audit", context["data"]["draft"])
        self.assertEqual(context["data"]["draft"]["rooms"], [])
        for key, value in (("draft_version", 1), ("replace_ids", ["r"])):
            altered = decode(partial.messages[1]["content"])
            altered["data"]["draft"][key] = value
            messages = runtime.first_messages(self.prompts["Analyst"], altered)
            with self.assertRaisesRegex(Denied, "disclosure_denied"):
                body(MODEL, messages, partial.definitions, policy=self.wires["Analyst"])

    def test_limit_detail_rows_and_deny_oversize_native_difference(self):
        draft = self.advance(self.first, capacity(2))
        invalid = self.advance(draft, trip(*["missing"] * 10), "publish_brief")
        summary = self.summary(invalid)
        self.assertEqual((summary["remaining"], len(summary["details"])), (10, 8))
        args = capacity(1)
        args["basis"]["departments"][0]["other_peak"] = 1_000_000
        args["draft_version"] = 1
        args["replace_ids"] = ["r", "l"]
        huge = self.advance(invalid, args)
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.reserve(huge)
        self.assertEqual(self.session.status()["attempts"], 3)
