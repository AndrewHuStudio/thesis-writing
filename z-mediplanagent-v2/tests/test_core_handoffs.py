"""Registered role handoffs at the final JSON and pre-transport gates, in an empty journal."""
from dataclasses import replace
from uuid import uuid4

from core.data import Denied, encode, fingerprint
from core.disclosure import policies
from core.handoff import delegation_goals
from core.provider import reserve_request
from core.runtime import delegate_frame, prepare_turn
from test_agents_batches import staged
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_tools_medigraph import semantics


class Handoffs(NativeTurns):
    def setUp(self):
        self.start(specimen())

    def authorize(self, **changes):
        self.access = replace(self.access, tools=self.access.tools | changes)
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)

    def open_task(self, role, index=0):
        self.parent = self.current(self.parent)
        goal = delegation_goals(self.roles["Lead"], self.access.tools)[role][index]
        return delegate_frame(self.roles, self.prompts, self.session, self.access, self.parent,
                              dict(role=role, goal=goal))

    def step(self, frame, name, args, expected=None):
        self.assertIn(name, self.visible(frame)[1])
        record = self.call(frame, name, args)
        self.assertEqual(record["result"]["error"], expected)
        return self.current(frame, record)

    def reserve(self, frame):
        seq = self.session.status()["attempts"] + 1
        return reserve_request(self.session, frame.role, fingerprint(seq), self.raw(frame))

    def returned(self, child, published):
        ref = self.session.reads.finish(child.role, child.task_id)
        self.assertEqual(ref, dict(role=child.role, task=child.task_id, published=published))
        return self.current(self.parent, dict(name="delegate", result=ref))

    def organized(self):
        analyst = self.step(self.open_task("Analyst"), "audit_program", capacity(2))
        analyst = self.step(analyst, "publish_brief", trip("l", "r"))
        self.parent = self.returned(analyst, {"draft": 1, "brief": 1})
        lead = self.visible(self.parent)[0]
        topo = self.open_task("Topology")
        received = self.visible(topo)[0]
        self.assertEqual(received["data"]["brief"], lead["data"]["brief"])
        self.assertEqual(received["versions"]["brief"], 1)
        self.assertNotIn("draft", received["data"])
        prediction = dict(brief_version=1, method="Frequency", spaces=semantics())
        topo = self.step(topo, "predict_access", prediction)
        topo = self.step(topo, "publish_topology", organization())
        self.parent = self.returned(topo, {"predictions": 1, "topology": 1})
        self.assertEqual(self.visible(self.parent)[0]["data"]["topology"]["links"], organization()["links"])

    def test_distinct_unpublished_goals_and_identical_input(self):
        read = self.open_task("Analyst", -1)
        self.reserve(read)
        read = self.step(read, "read_commission", {})
        first = self.returned(read, {})
        self.assertEqual(self.visible(first)[0]["receipts"][0]["status"], "no_publication")
        self.reserve(first)
        audit = self.open_task("Analyst", 1)
        self.reserve(audit)
        failed = self.step(audit, "audit_program", capacity(1), "unbalanced_program")
        self.assertEqual(self.visible(failed)[0]["receipts"][0]["remaining"], 2)
        second = self.returned(failed, {})
        context, tools = self.visible(second)
        self.assertEqual(context["data"], {"project": self.project})
        self.assertEqual(context["receipts"], [dict(name="delegate", role="Analyst", task=audit.task_id,
                                                    status="no_publication", published={})])
        self.assertNotIn(b"shortfall", encode(context))
        self.assertEqual(self.reserve(second), 4)
        offered = tools["delegate"]["properties"]["goal"]["enum"]
        self.assertNotIn(read.objective, offered)
        self.assertNotIn(audit.objective, offered)
        self.assertIn(self.open_task("Analyst").objective, offered)
        raw = self.raw(second)
        with self.assertRaisesRegex(Denied, "no_progress"):
            self.reserve(second)
        with self.assertRaisesRegex(Denied, "task_finished"):
            reserve_request(self.session, "Lead", fingerprint(6), raw)
        end = self.db.read_terminal("local")
        self.assertEqual((end["attempts"], end["stop"]["same_as"]), (4, 4))
        self.assertTrue(all(step["delivery"] == "not_sent" for step in end["steps"]))

    def test_return_requires_actual_parent_child_and_publications(self):
        child = self.step(self.open_task("Analyst"), "audit_program", capacity(2))
        other = self.open_task("Analyst")
        unexecuted = dict(role=other.role, task=other.task_id, published={})
        with self.assertRaises(Denied):
            self.raw(self.current(self.parent, dict(name="delegate", result=unexecuted)))
        lead = self.returned(child, {"draft": 1})
        self.assertEqual(self.visible(lead)[0]["receipts"][0]["published"], {"draft": 1})
        another = prepare_turn(self.roles, self.prompts, self.session, self.access, "Lead",
                               lead.objective, uuid4().hex)
        ref = dict(role=child.role, task=child.task_id, published={"draft": 1})
        for parent, change in ((lead, {"published": {}}), (lead, {"task": other.task_id}),
                               (lead, {"task": uuid4().hex}), (another, {}),
                               (lead, {"role": "Topology", "published": {}})):
            with self.subTest(change=change), self.assertRaises(Denied):
                self.raw(self.current(parent, dict(name="delegate", result=ref | change)))
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_registered_task_cannot_swap_to_another_approved_goal_or_role(self):
        frame = self.open_task("Analyst")
        for role in ("Analyst", "Topology"):
            objective = delegation_goals(self.roles["Lead"], self.access.tools)[role][1]
            with self.subTest(role=role), self.assertRaises(Denied):
                self.raw(self.current(replace(frame, role=role, objective=objective)))
        with self.assertRaises(Denied):
            self.raw(self.current(replace(frame, task_id=uuid4().hex)))

    def test_success_and_station_list_cannot_move_to_another_task(self):
        frame = self.open_task("Analyst")
        save = self.call(frame, "audit_program", capacity(2))
        with self.subTest(tool="audit_program"), self.assertRaises(Denied):
            self.raw(self.current(self.open_task("Analyst"), save))
        frame = self.current(frame, save)
        result = self.call(frame, "journey_stations", {"draft_version": 1})
        self.assertEqual(self.visible(self.current(frame, result))[0]["receipts"][0]["stations"]["staff"], ["r"])
        for target in (self.open_task("Analyst"), replace(frame, task_id=uuid4().hex)):
            with self.subTest(tool="journey_stations", task=target.task_id), self.assertRaises(Denied):
                self.raw(self.current(target, result))

    def test_authorized_same_turn_read_and_write_keep_both_receipts(self):
        self.access = replace(self.access, parallel=True)
        self.authorize()
        frame = self.open_task("Analyst")
        sequence = self.reserve(frame)
        self.access.check(frame.role, ["read_commission", "audit_program"])
        read = self.call(frame, "read_commission", {}, sequence=sequence)
        saved = self.call(frame, "audit_program", capacity(2), sequence=sequence)
        updated = self.current(frame, read, saved)
        context = self.visible(updated)[0]
        self.assertEqual([r["published"] for r in context["receipts"]], [{}, {"draft": 1}])
        self.assertEqual(context["receipts"][0]["status"], "ok")
        self.assertEqual(self.reserve(updated), 2)
        self.call(updated, "journey_stations", {"draft_version": 1}, sequence=2)
        with self.assertRaises(Denied):
            self.raw(updated)

    def test_unpublished_missing_use_then_revised_draft_restores_exact_goal(self):
        self.start(specimen() | {"commission": "应提供接诊、等候。必设储藏。"})
        draft = self.step(self.open_task("Analyst", 1), "audit_program", capacity(2))
        self.returned(draft, {"draft": 1})
        publish = self.open_task("Analyst", 2)
        rejected = self.step(publish, "publish_brief", trip("l", "r"), "unbalanced_program")
        correction, = self.visible(rejected)[0]["receipts"]
        self.assertEqual(correction["details"], [dict(path="basis.scope[2].function", code="missing")])
        read = self.step(rejected, "read_commission", {})
        self.assertEqual(self.visible(read)[0]["receipts"][1:], [correction])
        parent = self.returned(read, {})
        context, tools = self.visible(parent)
        self.assertEqual(context["receipts"][0]["status"], "no_publication")
        self.assertEqual(set(context["data"]), {"project", "draft"})
        self.assertNotIn(b"basis.scope", encode(context))
        self.assertNotIn(publish.objective, tools["delegate"]["properties"]["goal"]["enum"])
        self.assertNotIn("brief", self.visible(self.open_task("Topology", -1))[0]["data"])
        room = dict(id="w", department="辅助", function="储藏", name="物资间", access=["staff"],
                    positions=0, min_area=5, max_area=9)
        edit = dict(project_version=1, draft_version=1, rooms=[room])
        repaired = self.step(self.open_task("Analyst", 1), "audit_program", edit)
        self.returned(repaired, {"draft": 2})
        next_task = self.open_task("Analyst", 2)
        self.assertEqual(next_task.objective, publish.objective)
        self.assertNotIn("receipts", self.visible(next_task)[0])
        done = self.step(next_task, "publish_brief", trip("l", "r") | {"draft_version": 2})
        lead = self.visible(self.returned(done, {"brief": 1}))[0]
        topo = self.visible(self.open_task("Topology"))[0]
        self.assertEqual(lead["data"]["brief"], topo["data"]["brief"])
        self.assertEqual(topo["data"]["brief"]["rooms"][-1], room)

    def test_staged_gaps_survive_read_and_are_replaced_by_current_batch(self):
        initial, rooms = staged()
        partial = self.step(self.open_task("Analyst"), "audit_program", initial)
        first = self.visible(partial)[0]["receipts"][0]
        self.assertEqual(first["remaining"], 4)
        read = self.step(partial, "read_commission", {})
        self.assertEqual(self.visible(read)[0]["receipts"][1:], [first])
        saved = self.step(read, "audit_program", dict(project_version=1, draft_version=1, rooms=rooms[:1]))
        second, = self.visible(saved)[0]["receipts"]
        self.assertEqual((second["remaining"], second["published"]), (1, {"draft": 2}))
        parent = self.returned(saved, {"draft": 2})
        context = self.visible(parent)[0]
        self.assertNotIn("audit", context["data"]["draft"])
        self.assertNotIn("brief", context["data"])
        self.assertNotIn(b"details", encode(context["receipts"]))

    def test_missing_dependency_after_read_keeps_only_approved_correction(self):
        layout = self.open_task("Layout", -1)
        self.assertNotIn("solve_layout", self.visible(layout)[1])
        args = dict(brief_version=1, topology_version=1, rationale="检查前置版本")
        # A direct tool call still fails safely below the model-facing gate.
        result = self.call(layout, "solve_layout", args)
        self.assertEqual(result["result"]["error"], "missing_dependency")
        failed = self.current(layout, result)
        correction, = self.visible(failed)[0]["receipts"]
        self.assertEqual(correction["key"], "brief")
        read = self.step(failed, "read_commission", {})
        self.assertEqual(self.visible(read)[0]["receipts"][1:], [correction])

    def test_no_audit_authority_never_discloses_program_details_or_blocks_codes(self):
        args, rooms = staged()
        self.step(self.open_task("Analyst"), "audit_program", args | {"rooms": rooms[:1]})
        self.authorize(Analyst=("journey_stations", "publish_brief"))
        for tool, payload in (("journey_stations", dict(draft_version=1)), ("publish_brief", trip("l", "r"))):
            with self.subTest(tool=tool):
                failed = self.step(self.open_task("Analyst"), tool, payload, "unbalanced_program")
                context, offered = self.visible(failed)
                self.assertNotIn("audit_program", offered)
                summary, = context["receipts"]
                self.assertEqual(summary["issues"], ["total_mismatch"])
                self.assertEqual(set(summary), {"name", "revision", "published", "category", "issues"})

    def test_indirectly_expired_inputs_cannot_reserve_or_execute_then_repair(self):
        self.authorize(Lead=(*self.access.tools["Lead"], "request_revision"))
        self.organized()
        change = dict(target="Analyst", source="topology", source_version=1, reason="仅供本地", affected=["r"])
        self.step(self.current(self.parent), "request_revision", change)
        old = [self.open_task(role, -1) for role in ("Topology", "Layout")]
        before = self.visible(old[1])[0]
        self.assertEqual(set(before["data"]), {"project", "revision", "brief", "topology"})
        self.assertNotIn("reason", before["data"]["revision"])
        analyst = self.open_task("Analyst")
        edit = dict(project_version=1, draft_version=1, replace_ids=["r"],
                    rooms=[capacity(2)["rooms"][0] | {"min_area": 15}])
        analyst = self.step(analyst, "audit_program", edit)
        for frame in old:
            with self.subTest(role=frame.role), self.assertRaisesRegex(Denied, "stale_turn"):
                self.reserve(frame)
            fresh = self.visible(self.current(frame))[0]
            self.assertEqual(fresh["versions"], frame.turn.versions)
            self.assertEqual(set(fresh["data"]), {"project", "revision"})
        args = dict(brief_version=1, topology_version=1, rationale="同版核对")
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.call(old[1], "solve_layout", args)
        self.assertEqual(self.session.status()["attempts"], 0)
        self.step(analyst, "publish_brief", trip("l", "r") | {"draft_version": 2})
        topo = self.open_task("Topology")
        self.assertNotIn("predictions", self.visible(topo)[0]["data"])
        self.assertEqual(self.visible(topo)[0]["data"]["brief"]["rooms"][0]["min_area"], 15)
        prediction = dict(brief_version=2, method="Frequency", spaces=semantics())
        topo = self.step(topo, "predict_access", prediction)
        self.step(topo, "publish_topology", organization() | dict(brief_version=2, predictions_version=2))
        layout = self.open_task("Layout")
        data = self.visible(layout)[0]["data"]
        self.assertEqual(set(data), {"project", "brief", "topology", "revision"})
        self.assertEqual(data["topology"]["brief_version"], 2)
        self.assertNotIn("audit", data["brief"])
        self.assertEqual(self.reserve(layout), 1)
        solved = self.step(layout, "solve_layout", args | dict(brief_version=2, topology_version=2))
        self.assertEqual(self.visible(solved)[0]["receipts"][0]["summary"]["status"], "feasible")

    def test_unchanged_native_publications_do_not_invalidate_dependents(self):
        self.organized()
        before = self.session.status()
        prediction = dict(brief_version=1, method="Frequency", spaces=semantics())
        for role, tool, args in (("Topology", "publish_topology", organization()),
                                 ("Topology", "predict_access", prediction),
                                 ("Analyst", "publish_brief", trip("l", "r"))):
            with self.subTest(tool=tool):
                frame = self.step(self.open_task(role), tool, args)
                self.assertEqual(self.visible(frame)[0]["receipts"][0]["published"], {})
                self.assertEqual(self.session.status(), before)
        self.assertIn("topology", self.visible(self.open_task("Layout"))[0]["data"])
