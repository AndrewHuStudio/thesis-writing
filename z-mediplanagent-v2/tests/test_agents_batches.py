"""Isolated native planning transactions. No generated responses or five-specialty plans."""
from copy import deepcopy

from core.data import Denied, encode
from core.runtime import validate_action
from core.validation import InvalidArguments
from test_agents_commission import NativeTurns
from test_agents_program import program
from test_core_outbound import specimen


def plan():
    return program() | {"project_version": 1}


def staged():
    args = plan()
    rooms = args.pop("rooms")
    basis = args["basis"]
    del basis["daily"], basis["first_peak"]
    basis["scope"] = [dict(department="诊疗", function="接诊", count=1, source="接诊"),
                      dict(department="公共", function="等候", count=1, source="等候")]
    return args, rooms


def grouped(groups, count):
    args = plan()
    basis = args["basis"]
    row = basis["departments"][0]
    basis.update(daily=row["daily"] * groups, first_peak=row["first_peak"] * groups,
                 departments=[row | dict(department=f"G{i}") for i in range(groups)])
    room = args["rooms"][0]
    args["rooms"] = [room | dict(id=f"R{i}", department=f"G{i % groups}") for i in range(count)]
    return args


def batches(full, batch_size, source):
    declaration = deepcopy(full)
    rooms = declaration.pop("rooms")
    basis = declaration["basis"]
    basis["scope"] = [dict(department=d["department"], function="接诊", source=source,
                           count=sum(room["department"] == d["department"] for room in rooms))
                      for d in basis["departments"]]
    yield declaration
    for version, start in enumerate(range(0, len(rooms), batch_size), 1):
        yield dict(project_version=1, draft_version=version, rooms=rooms[start:start + batch_size])


class Batches(NativeTurns):
    def setUp(self):
        self.start(specimen() | {"commission": "门诊应提供接诊、等候。"})
        self.frame = self.child("Analyst")

    def submit(self, args, tool="audit_program"):
        context, tools = self.visible(self.frame)
        feedback = validate_action(tool, args, tools, self.access, "Analyst", context["task"])
        self.assertIsNone(feedback)
        receipt = self.call(self.frame, tool, args)
        self.frame = self.current(self.frame, receipt)
        visible = self.visible(self.frame)[0]
        self.assertNotIn("audit", visible["data"].get("draft", {}))
        return receipt["result"], visible

    def test_unversioned_second_full_program_cannot_replace_first_room(self):
        p = plan()
        r = p | dict(rooms=p["rooms"][:1])
        q = r | dict(rooms=[r["rooms"][0] | dict(id="q")])
        self.assertEqual(self.submit(r)[0]["published"], {"draft": 1})
        result, ctx = self.submit(q)
        self.assertEqual(result["error"], "stale_version")
        self.assertEqual(ctx["data"]["draft"]["rooms"], r["rooms"])
        self.assertEqual(ctx["versions"]["draft"], 1)

    def test_full_replay_preserves_revision_and_draft_version(self):
        self.submit(plan())
        status = self.session.status()
        repeated, ctx = self.submit(plan())
        self.assertEqual(repeated["published"], {})
        self.assertEqual(self.session.status(), status)
        self.assertEqual(ctx["data"]["draft"], plan())

    def test_evidence_then_rooms_preserves_each_batch_and_requires_all_groups(self):
        args, rooms = staged()
        result, ctx = self.submit(args)
        self.assertEqual(result["published"], {"draft": 1})
        self.assertEqual(ctx["data"]["draft"], args | {"rooms": []})
        self.assertEqual(result["output"]["stations"], {})
        report = result["output"]["audit"]
        self.assertEqual((report["daily"], report["first_peak"]), (64, 8))
        self.assertEqual([i["difference"] for i in report["issues"] if i["path"].endswith(".count")], [-1, -1])
        gaps = [dict(path=f"basis.scope[{i}].count", code="total_mismatch", difference=-1) for i in range(2)]
        self.assertEqual(ctx["receipts"], [dict(name="audit_program", published={"draft": 1}, revision=2,
                         stations={}, remaining=4, details=[
                             dict(path="basis.departments[0].daily", code="daily_shortage", shortfall=64),
                             dict(path="basis.departments[0].first_peak", code="hourly_shortage", shortfall=8),
                             *gaps])])
        first = dict(project_version=1, draft_version=1, rooms=rooms[:1])
        result, ctx = self.submit(first)
        self.assertEqual(result["published"], {"draft": 2})
        self.assertEqual(ctx["data"]["draft"]["rooms"], rooms[:1])
        self.assertEqual(ctx["receipts"], [dict(name="audit_program", published={"draft": 2}, revision=3,
                         stations={}, remaining=1, details=gaps[1:])])
        for tool, request in (("journey_stations", dict(draft_version=2)),
                              ("publish_brief", dict(draft_version=2, journeys=[
                               dict(id="v", actor="patient", stops=["l", "r"])]))):
            failure, ctx = self.submit(request, tool)
            self.assertEqual(failure["error"], "unbalanced_program")
            self.assertEqual(failure["output"]["issues"][0]["path"], "basis.scope[1].count")
            self.assertEqual(ctx["versions"]["brief"], 0)
        result, ctx = self.submit(first | dict(draft_version=2, rooms=rooms[1:]))
        self.assertEqual(ctx["data"]["draft"]["rooms"], rooms)
        self.assertEqual(result["published"], {"draft": 3})
        self.assertEqual(ctx["receipts"], [dict(name="audit_program", published={"draft": 3}, revision=4,
                         stations={"patient": ["r", "l"], "staff": ["r"]})])
        self.assertEqual(self.session.provenance("draft")["dependencies"], {"project": 1})
        self.assertEqual(self.session.provenance("draft")["history"]["draft"], 2)

    def test_workload_before_scope_is_a_draft_not_a_releasable_program(self):
        args, _ = staged()
        del args["basis"]["scope"]
        saved, ctx = self.submit(args)
        self.assertEqual(saved["published"], {"draft": 1})
        self.assertEqual(ctx["data"]["draft"], args | {"rooms": []})
        self.assertIn(dict(path="basis.scope", code="missing"), ctx["receipts"][0]["details"])
        failure, ctx = self.submit(dict(draft_version=1), "journey_stations")
        self.assertEqual(failure["error"], "unbalanced_program")
        self.assertEqual(ctx["versions"]["brief"], 0)

    def test_missing_or_conflicting_evidence_cannot_create_draft(self):
        for problem, path in (("empty_assumptions", "assumptions"), ("unsupported_scope", "basis.scope[0].source"),
                              ("wrong_total", "basis.first_peak"), ("missing_load", "basis.daily"),
                              ("not_reciprocal", "basis.departments[0].hourly_per_position"),
                              ("missing_pool", "basis.departments[0].department")):
            with self.subTest(problem=problem):
                args, _ = staged()
                basis = args["basis"]
                row = basis["departments"][0]
                if problem == "empty_assumptions":
                    args["assumptions"] = []
                elif problem == "unsupported_scope":
                    basis["scope"][0]["source"] = "过期委托"
                elif problem == "wrong_total":
                    basis["first_peak"] = 10
                elif problem == "missing_load":
                    del row["daily"]
                    row["daily_share"] = 1
                elif problem == "not_reciprocal":
                    row["hourly_per_position"] = 3
                else:
                    basis["scope"].pop(0)
                failure, ctx = self.submit(args)
                self.assertEqual(failure["error"], "unbalanced_program")
                self.assertIn(path, {i["path"] for i in failure["output"]["issues"]})
                self.assertEqual(ctx["versions"]["draft"], 0)
                self.assertNotIn("draft", ctx["data"])
        args, _ = staged()
        del args["basis"]["departments"][0]["source"]
        with self.assertRaises(InvalidArguments):
            self.call(self.frame, "audit_program", args)

    def test_explicit_scope_cannot_be_bypassed_by_a_partial_full_submission(self):
        args, rooms = staged()
        saved, ctx = self.submit(args | {"rooms": rooms[:1]})
        self.assertEqual(saved["published"], {"draft": 1})
        self.assertEqual(ctx["receipts"][0]["stations"], {})
        before = ctx["data"]["draft"]
        smaller = deepcopy(args["basis"])
        smaller["scope"].pop()
        repeated, ctx = self.submit(dict(project_version=1, draft_version=1, basis=smaller))
        self.assertEqual(repeated["published"], {})
        self.assertEqual(ctx["data"]["draft"], before)
        for row in (rooms[0] | {"id": "another"}, rooms[1] | {"function": "未申报用途"}):
            failure, ctx = self.submit(dict(project_version=1, draft_version=1, rooms=[row]))
            self.assertEqual(failure["error"], "unbalanced_program")
            self.assertEqual(ctx["data"]["draft"], before)
        self.assertEqual(self.session.status()["versions"], {"project": 1, "draft": 1})

    def test_unrelated_unfilled_group_cannot_hide_an_invalid_service_batch(self):
        initial, rooms = staged()
        self.submit(initial)
        inadequate = rooms[0] | {"positions": 1}
        rejected, ctx = self.submit(dict(project_version=1, draft_version=1, rooms=[inadequate]))
        self.assertEqual(rejected["error"], "unbalanced_program")
        self.assertEqual(ctx["data"]["draft"]["rooms"], [])
        self.assertEqual(ctx["versions"]["draft"], 1)
        self.assertEqual({i["shortfall"] for i in rejected["output"]["issues"] if "shortfall" in i}, {4, 32})
        valid, ctx = self.submit(dict(project_version=1, draft_version=1, rooms=rooms))
        self.assertEqual(valid["published"], {"draft": 2})
        self.assertEqual(ctx["data"]["draft"]["rooms"], rooms)

    def test_local_basis_revision_preserves_other_groups_and_independent_targets(self):
        initial = next(batches(grouped(2, 4), 2, "接诊"))
        self.submit(initial)
        row = initial["basis"]["departments"][0]
        args = dict(project_version=1, draft_version=1,
                    basis=dict(source=initial["basis"]["source"], departments=[row | {"daily": 60}]))
        rejected, ctx = self.submit(args)
        self.assertEqual(rejected["error"], "unbalanced_program")
        self.assertIn(dict(path="basis.daily", code="total_mismatch", difference=-4),
                      ctx["receipts"][0]["details"])
        self.assertEqual(ctx["data"]["draft"]["basis"], initial["basis"])
        expected = deepcopy(initial["basis"])
        expected["departments"][0]["minutes"] = 12
        args["basis"]["departments"] = [row | {"minutes": 12}]
        revised, ctx = self.submit(args)
        self.assertEqual(ctx["data"]["draft"]["basis"], expected)
        self.assertEqual(revised["published"], {"draft": 2})
        self.assertEqual(revised["output"]["audit"]["departments"][0]["hourly_per_position"], 5)
        unchanged, ctx = self.submit(args | {"draft_version": 2})
        self.assertEqual(unchanged["published"], {})
        self.assertEqual(ctx["versions"]["draft"], 2)

    def test_atomic_revisions_conflicts_replays_and_changed_versions(self):
        args, rooms = staged()
        initial = self.frame
        saved, ctx = self.submit(args | {"rooms": rooms})
        self.assertEqual(saved["published"], {"draft": 1})
        before = ctx["data"]["draft"]
        changed = rooms[1] | {"max_area": 38}
        base = dict(project_version=1, draft_version=1, rooms=[changed])
        edit = base | {"replace_ids": ["l"]}
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.call(initial, "audit_program", edit)
        for invalid in (base, edit | {"replace_ids": ["absent"]}, edit | {"replace_ids": ["l", "r"]},
                        edit | {"rooms": [changed | {"id": "r"}]}, base | {"rooms": [changed, changed]},
                        edit | {"rooms": [changed | {"max_area": 5}]},
                        dict(project_version=1, draft_version=1, replace_ids=["r"],
                             rooms=[rooms[0] | {"positions": 0}])):
            result, ctx = self.submit(invalid)
            self.assertEqual(result["error"], "unbalanced_program")
            self.assertEqual(result["published"], {})
            self.assertEqual(ctx["data"]["draft"], before)
        result, ctx = self.submit(edit)
        self.assertEqual(result["published"], {"draft": 2})
        expected = before | {"rooms": [rooms[0], changed]}
        self.assertEqual(ctx["data"]["draft"], expected)
        for older, key in ((edit, "draft"), (edit | {"draft_version": 2, "project_version": 2}, "project")):
            failure, ctx = self.submit(older)
            self.assertEqual(failure["error"], "stale_version")
            self.assertEqual(ctx["receipts"][0]["key"], key)
        for repeat in (edit, base):
            result, ctx = self.submit(repeat | {"draft_version": 2})
            self.assertEqual(result["published"], {})
            self.assertEqual(ctx["data"]["draft"], expected)
        self.assertEqual(self.session.status(), {"revision": 3, "versions": {"project": 1, "draft": 2}, "attempts": 0})

    def test_only_complete_version_reaches_lead_and_topology(self):
        initial, rooms = staged()
        self.submit(initial)
        self.parent = self.current(self.parent)
        provisional = self.visible(self.parent)[0]
        self.assertEqual(provisional["data"]["draft"], initial | {"rooms": []})
        self.assertNotIn("brief", provisional["data"])
        premature = self.visible(self.child("Topology", commission_review=True))[0]
        self.assertEqual(premature["data"], {"project": self.project})
        self.assertEqual(premature["versions"]["brief"], 0)
        self.submit(dict(project_version=1, draft_version=1, rooms=rooms[:1]))
        self.submit(dict(project_version=1, draft_version=2, rooms=rooms[1:]))
        stations, _ = self.submit(dict(draft_version=3), "journey_stations")
        self.assertEqual(stations["output"]["stations"], {"patient": ["r", "l"], "staff": ["r"]})
        journey = dict(draft_version=3, journeys=[dict(id="v", actor="patient", stops=["l", "r"])])
        stale, _ = self.submit(journey | {"draft_version": 2}, "publish_brief")
        self.assertEqual(stale["error"], "stale_version")
        published, child = self.submit(journey, "publish_brief")
        self.assertEqual(published["published"], {"brief": 1})
        self.assertNotIn("brief", child["data"])
        self.parent = self.current(self.parent)
        expected = initial | {"rooms": rooms} | journey
        lead = self.visible(self.parent)[0]
        topology = self.visible(self.child("Topology"))[0]
        for view in (lead, topology):
            self.assertEqual(view["versions"]["brief"], 1)
            self.assertEqual(view["data"]["brief"], expected)
        self.assertNotIn("draft", topology["data"])
        self.submit(dict(project_version=1, draft_version=3, replace_ids=["r"],
                         rooms=[rooms[0] | {"name": "复核诊室"}]))
        self.parent = self.current(self.parent)
        for current in (self.parent, self.child("Topology", commission_review=True)):
            self.assertNotIn("brief", self.visible(current)[0]["data"])

    def test_medium_and_large_batches_keep_every_row_and_reduce_largest_action(self):
        for groups, count, size in ((4, 26, 10), (8, 75, 15)):
            with self.subTest(count=count):
                self.start(specimen() | {"commission": f"接诊共{count}室。"})
                self.frame = self.child("Analyst")
                full = grouped(groups, count)
                actions = list(batches(full, size, "接诊"))
                self.assertLess(max(len(encode(a)) for a in actions), len(encode(full)))
                for step, args in enumerate(actions, 1):
                    result, ctx = self.submit(args)
                    self.assertEqual(result["published"], {"draft": step})
                    self.assertEqual(ctx["data"]["draft"]["rooms"], full["rooms"][:(step - 1) * size])
                    self.assertEqual(bool(ctx["receipts"][0]["stations"]), step == len(actions))
                publication, _ = self.submit(dict(draft_version=len(actions), journeys=[
                    dict(id="j", actor="staff", stops=["R0", "R1"])]), "publish_brief")
                self.assertEqual(publication["published"], {"brief": 1})
                self.assertEqual(publication["output"]["room_count"], count)
                self.assertEqual(self.session.status()["attempts"], 0)
