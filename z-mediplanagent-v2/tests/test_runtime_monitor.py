"""Isolated protocol tests at the pre-debit boundary. No network or live installation."""
from dataclasses import replace
from unittest.mock import patch

from core.authority import Permissions, design_review
from core.budget import PauseRequested
from core.data import Denied
from core.store import Journal
from core.disclosure import policies
from core.host import MODEL
from core.monitor import signature
from core.provider import body, reserve_request
from core.runtime import delegate_frame, prepare_turn
from test_agents_batches import staged
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_core_resume import ProtocolCase, call


def resize(version, area):
    room = capacity(2)["rooms"][0] | {"max_area": area}
    return [call("audit_program", project_version=1, draft_version=version,
                 replace_ids=[room["id"]], rooms=[room])]


class Convergence(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.project = specimen()
        self.goal = self.project["commission"]
        self.grant = Permissions({"Lead": ("delegate", "report_blocked"),
                                  "Analyst": ("audit_program", "publish_brief")},
                                 False, "role_context_tools_same_role_validation", autonomous=True)

    def test_oscillating_draft_pauses_before_debit_and_resumes_same_assignment(self):
        with self.assertRaisesRegex(PauseRequested, "design_cycle"):
            self.run_round(12, [self.delegate()], [call("audit_program", **capacity(2))],
                           resize(1, 25), resize(2, 22))
        journal = Journal(self.path)
        report = journal.usage("job")
        self.assertEqual((report["state"], report["attempts"], report["revision"]), ("paused", 4, 4))
        monitor = report["monitor"]
        self.assertEqual(monitor["trigger"]["same_as"], 3)
        self.assertEqual(monitor["trigger"]["role"], "Analyst")
        self.assertEqual(monitor["last_progress"]["sequence"], 3)
        self.assertNotIn("诊室", str(report))
        task = self.inputs[-1][1]["task"]
        self.run_round(12, [call("publish_brief", **(trip("l", "r") | {"draft_version": 3}))], [])
        self.assertEqual(self.inputs[4][1]["task"], task)
        self.assertEqual(self.inputs[4][1]["versions"]["draft"], 3)
        self.assertEqual(self.inputs[5][1]["versions"]["brief"], 1)
        self.assertEqual(journal.usage("job")["attempts"], 6)

    def test_progress_continues_without_fixed_count_or_token_threshold(self):
        changes = [resize(i, 22+i) for i in range(1, 42)]
        self.run_round(None, [self.delegate()], [call("audit_program", **capacity(2))],
                       *changes, [call("publish_brief", **(trip("l", "r") | {"draft_version": 42}))], [],
                       usage={"total_tokens": 9000})
        report = Journal(self.path).usage("job")
        self.assertEqual(report["attempts"], 45)
        self.assertEqual(report["monitor"]["total_tokens"], 405000)
        self.assertEqual(report["monitor"]["last_progress"]["sequence"], 44)
        self.assertEqual(self.inputs[-1][1]["versions"]["brief"], 1)
        self.assertNotIn("task_limit", report)

    def test_reworded_documents_with_identical_unresolved_feedback_do_not_advance(self):
        initial, rooms = staged()
        partial = initial | {"rooms": rooms[:1]}
        reworded = dict(project_version=1, draft_version=1, basis=initial["basis"] | {"source": "重新核对原有委托"},
                        assumptions=["沿用原定工位并复核"])
        with self.assertRaisesRegex(PauseRequested, "unresolved_feedback"):
            self.run_round(None, [self.delegate()], [call("audit_program", **partial)],
                           [call("audit_program", **reworded)])
        status = Journal(self.path).usage("job")
        self.assertEqual((status["attempts"], status["revision"]), (3, 3))
        self.assertEqual(status["monitor"]["last_progress"]["sequence"], 2)
        self.assertEqual(status["monitor"]["trigger"]["same_as"], 2)
        self.assertEqual(status["monitor"]["trigger"]["remaining"], 1)
        self.run_round(None, [call("audit_program", project_version=1, draft_version=2, rooms=rooms[1:])],
                       [call("publish_brief", **(trip("l", "r") | {"draft_version": 3}))], [])
        self.assertEqual(self.inputs[3][1]["recovery"], "unresolved_feedback")
        self.assertEqual(self.inputs[-1][1]["versions"]["brief"], 1)

    def test_shrinking_deficit_for_the_same_item_is_progress(self):
        initial, rooms = staged()
        initial["basis"]["scope"][1]["count"] = 2
        initial["rooms"] = rooms[:1]
        self.run_round(None, [self.delegate()], [call("audit_program", **initial)],
                       [call("audit_program", project_version=1, draft_version=1, rooms=rooms[1:])],
                       [call("audit_program", project_version=1, draft_version=2, rooms=[rooms[1] | {"id": "alt"}])],
                       [call("publish_brief", **(trip("l", "r") | {"draft_version": 3}))], [])
        self.assertEqual(self.inputs[-1][1]["versions"]["brief"], 1)
        self.assertEqual(Journal(self.path).usage("job")["monitor"]["interruptions"], [])

    def test_same_visible_eight_issues_do_not_hide_progress_or_an_unresolved_ninth(self):
        initial, rooms = staged()
        service, waiting = initial["basis"]["scope"]
        initial["basis"]["scope"] = [service] + [
            waiting | dict(department=f"公共{i}", count=2) for i in range(9)]
        initial["rooms"] = rooms[:1]
        extra = rooms[1] | {"department": "公共8"}
        with self.assertRaisesRegex(PauseRequested, "unresolved_feedback"):
            self.run_round(None, [self.delegate()], [call("audit_program", **initial)],
                           [call("audit_program", project_version=1, draft_version=1, rooms=[extra])],
                           [call("audit_program", project_version=1, draft_version=2, basis=initial["basis"],
                                 assumptions=["仅修订说明，所有缺口不变"])])
        snapshots = [item[1] for item in self.inputs[2:]]
        self.assertEqual([row["versions"]["draft"] for row in snapshots], [1, 2])
        first, second = [row["receipts"][0] for row in snapshots]
        self.assertEqual((first["remaining"], len(first["details"])), (9, 8))
        self.assertEqual(first["details"], second["details"])
        usage = Journal(self.path).usage("job")
        self.assertEqual((usage["attempts"], usage["revision"]), (4, 4))
        self.assertEqual(usage["monitor"]["last_progress"]["sequence"], 3)
        trigger = usage["monitor"]["trigger"]
        self.assertEqual((trigger["same_as"], trigger["sequence"], trigger["remaining"]), (3, 5, 9))
        with self.assertRaisesRegex(PauseRequested, "unresolved_feedback"):
            self.run_round(None, [call("audit_program", project_version=1, draft_version=3,
                                       basis=initial["basis"], assumptions=["再次换版，仍未增加房间"])])
        resumed = Journal(self.path).usage("job")
        self.assertEqual((resumed["attempts"], resumed["revision"]), (5, 5))
        self.assertEqual(len(resumed["monitor"]["interruptions"]), 2)
        self.assertEqual(resumed["monitor"]["last_progress"]["sequence"], 3)

    def layout_without_inputs(self):
        self.grant = replace(self.grant, tools={"Lead": ("delegate", "report_blocked"),
                                               "Layout": ("solve_layout",)})
        return [call("solve_layout", brief_version=1, topology_version=1, rationale="尚无任务书")]

    def test_new_assignment_id_cannot_restart_the_same_specialist_input(self):
        db = Journal(self.path)
        session = db.begin("job", "initial", "run", 0, {"project": self.project}, None, permissions=self.grant)
        self.addCleanup(session.close)
        wire = policies(self.roles, self.prompts, self.grant, self.project, reads=session.reads)["Analyst"]
        args = (self.roles, self.prompts, session, self.grant)
        first = prepare_turn(*args, "Lead", self.goal, "a"*32)
        from core.handoff import delegation_goals
        goal = delegation_goals(self.roles["Lead"], self.grant.tools)["Analyst"][0]
        def submit(attempt):
            child = delegate_frame(*args, first, {"role": "Analyst", "goal": goal})
            raw = body(MODEL, child.messages, child.definitions, policy=wire)
            return reserve_request(session, child.role, attempt, raw)
        self.assertEqual(submit("first"), 1)
        with self.assertRaisesRegex(PauseRequested, "handoff_loop"):
            submit("duplicate")
        self.assertEqual(session.status()["attempts"], 1)

    def test_different_candidate_inspections_and_real_path_changes_are_distinct(self):
        ctx = dict(goal="评议", data={"project": self.project})
        def candidate(key):
            return dict(name="inspect_candidate", summary={"candidate_id": key, "pending": []})
        self.assertNotEqual(signature("Lead", ctx, [candidate("a"*64)], []),
                            signature("Lead", ctx, [candidate("b"*64)], []))
        def plan(a, b):
            return dict(ctx, data=ctx["data"] | {"brief": trip(a, b)})
        self.assertNotEqual(signature("Topology", plan("l", "r"), [], []),
                            signature("Topology", plan("r", "l"), [], []))

    def test_repeated_failed_tool_stops_before_new_debit_even_across_pauses(self):
        solve = self.layout_without_inputs()
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(3, [self.delegate("Layout")], solve, solve)
        with self.assertRaisesRegex(PauseRequested, "no_progress"):
            self.run_round(None)
        report = Journal(self.path).usage("job")
        self.assertEqual((report["attempts"], report["pause"]), (3, "no_progress"))
        self.assertEqual(report["monitor"]["trigger"]["same_as"], 3)
        self.assertEqual(report["monitor"]["trigger"]["sequence"], 4)
        self.run_round(None, [], [call("report_blocked", reason="缺任务书")])
        self.assertEqual(self.inputs[3][1]["recovery"], "no_progress")
        self.assertEqual(self.inputs[3][1]["task"], self.inputs[2][1]["task"])
        self.assertNotIn("recovery", self.inputs[4][1])
        self.assertEqual(Journal(self.path).read_terminal("job")["terminal"], "blocked")

    def test_expensive_repeated_correction_identifies_the_same_outstanding_problem(self):
        solve = self.layout_without_inputs()
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(2, [self.delegate("Layout")], solve, usage={"total_tokens": 150})
        with self.assertRaisesRegex(PauseRequested, "usage_anomaly"):
            self.run_round(None, solve, usage={"total_tokens": 1800})
        monitor = Journal(self.path).usage("job")["monitor"]
        self.assertEqual(monitor["trigger"]["signal"], "costlier_same_failure")
        self.assertEqual(monitor["total_tokens"], 2100)

    def test_impossible_usage_preserves_pending_child_and_never_resets_ledger(self):
        usage = dict(prompt_tokens=400, completion_tokens=10, total_tokens=2)
        with self.assertRaisesRegex(PauseRequested, "usage_anomaly"):
            self.run_round(None, [self.delegate()], usage=usage)
        before = Journal(self.path).usage("job")
        self.assertEqual(before["attempts"], 1)
        self.assertEqual(before["monitor"]["trigger"]["signal"], "inconsistent_usage")
        self.grant = replace(self.grant, autonomous=False)
        with self.assertRaisesRegex(Denied, "resume_scope_changed"):
            self.run_round(10)
        self.assertEqual(Journal(self.path).usage("job"), before)
        self.grant = replace(self.grant, autonomous=True)
        self.run_round(None, [], [call("report_blocked", reason="缺项")])
        self.assertEqual([s[0] for s in self.inputs], ["Lead", "Analyst", "Lead"])

    def test_expired_grant_at_clean_boundary_pauses_before_another_debit(self):
        self.grant = replace(self.grant, expires=2000)
        with patch("core.store.time", return_value=1000), patch("core.runtime.time", return_value=2001):
            with self.assertRaisesRegex(PauseRequested, "authorization_expired"):
                self.run_round(None)
        self.assertFalse(self.inputs)
        self.assertEqual(Journal(self.path).usage("job")["pause"], "authorization_expired")

    def test_autonomous_execution_still_obeys_explicit_task_ceiling(self):
        db = Journal(self.path)
        first = db.begin("job", "first", "run", 0, {"project": self.project}, None,
                         permissions=self.grant, task_limit=1)
        first.close()
        self.revision = 1
        self.run_round(None, [self.delegate()])
        status = db.usage("job")
        self.assertEqual((status["attempts"], status["terminal"]), (1, "limit_reached"))
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.run_round(None)

    def test_precheck_correction_survives_pause_before_first_publication(self):
        from test_agents_integration import organization
        from test_tools_medigraph import semantics
        self.grant = replace(design_review(self.catalog)[1], autonomous=True)
        conflict = organization()
        conflict["links"][0].update(kind="window", actors=[])
        conflict["reviews"][0].update(decision="reject", reason="传递窗")
        indirect = organization()
        indirect["links"].append(dict(indirect["links"][0], kind="indirect"))
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(6, [self.delegate()], [call("audit_program", **capacity(2))],
                           [call("publish_brief", **trip("l", "r"))], [self.delegate("Topology")],
                           [call("predict_access", brief_version=1, spaces=semantics())],
                           [call("publish_topology", **conflict)])
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(4, [call("publish_topology", **indirect)], [call("publish_topology", **organization())],
                           [self.delegate("Layout")],
                           [call("solve_layout", brief_version=1, topology_version=1, rationale="复核行程")])
        journal = Journal(self.path)
        status = journal.usage("job")
        self.assertEqual(status["monitor"]["last_progress"]["sequence"], 10)
        for index, code in enumerate(("journey_no_door_path", "indirect_no_path"), 6):
            role, context, _ = self.inputs[index]
            self.assertEqual(role, "Topology")
            self.assertEqual(context["receipts"][0]["issues"], [code])
            self.assertEqual(context["versions"]["topology"], 0)
            self.assertEqual(status["steps"][index-1]["diagnostic"]["issues"], [code])
        self.assertNotIn("layout", self.inputs[8][1]["data"])
        self.assertEqual(self.inputs[9][1]["versions"]["topology"], 1)
        session = journal.begin("job", "view", "resume", self.revision, {"project": self.project}, None,
                                permissions=self.grant)
        try:
            candidate = session.snapshot(("layout",), ()).data["layout"]["summary"]["candidates"][0]
        finally:
            session.close()
        choice = dict(candidate_id=candidate["candidate_id"], layout_version=1)
        self.run_round(None, [call("inspect_candidate", **choice)],
                       [call("select_candidate", **choice, reason="纠正后复核", pending=candidate["pending"])])
        report = journal.usage("job")["monitor"]
        self.assertEqual(report["status"], "selected")
        self.assertEqual(report["interruptions"], [])
        selected = journal.read_selection(journal.read_terminal("job")["receipt_id"], None)
        self.assertFalse(selected["selection"]["completed"])
        self.assertEqual(selected["versions"]["layout"], 1)
        self.assertNotIn("revision", selected["versions"])
