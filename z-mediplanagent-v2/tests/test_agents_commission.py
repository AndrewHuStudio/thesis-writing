"""Exercise native delegated turns and local pre-send checks without transport."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from app.commission import parse
from app.launch import assemble
from core.authority import Permissions
from core.data import Denied, decode, encode, fingerprint
from core.disclosure import policies
from core.engine import use_tool
from core.handoff import delegation_goals
from core.host import MODEL
from core.provider import body, reserve_request
from core.runtime import delegate_frame, prepare_turn, validate_action
from core.store import Journal
from test_agents_program import program
from test_app_original import EXAMPLE, PROJECT
from test_core_outbound import specimen


class NativeTurns(unittest.TestCase):
    def start(self, project, *, evidence=()):
        self.roles, names, self.prompts = assemble()
        excluded = {"request_revision", "report_planning_gaps", "plan_demand",
                    "publish_design_organization", "trial_layout"}
        if not evidence:
            excluded.update({"search_knowledge", "read_evidence"})
        tools = {r: tuple(t for t in ts if t not in excluded) for r, ts in names.items()}
        self.assertEqual({k: len(v) for k, v in tools.items()},
                         {"Lead": 6, "Analyst": 6 if evidence else 4, "Topology": 6, "Layout": 2})
        self.access = Permissions(tools, False, "role_context_tools_same_role_validation", evidence)
        tmp = TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="test_agents_")
        self.addCleanup(tmp.cleanup)
        self.db = Journal(Path(tmp.name) / "isolated.sqlite")
        self.session = self.db.begin("local", "unit", "run", 0, {"project": project}, 32)
        self.addCleanup(self.session.close)
        self.project = project
        self.wires = policies(self.roles, self.prompts, self.access, project, reads=self.session.reads)
        self.parent = prepare_turn(self.roles, self.prompts, self.session, self.access,
                                   "Lead", project["commission"], uuid4().hex)

    def child(self, role, *, commission_review=False):
        goals = delegation_goals(self.roles["Lead"], self.access.tools)
        return delegate_frame(self.roles, self.prompts, self.session, self.access, self.parent,
                              {"role": role, "goal": goals[role][-1 if commission_review else 0]})

    def current(self, frame, *records, feedback=None):
        return prepare_turn(self.roles, self.prompts, self.session, self.access, frame.role, frame.objective,
                            frame.task_id, records, feedback, parent_id=frame.parent_id)

    def raw(self, frame):
        return body(MODEL, frame.messages, frame.definitions, policy=self.wires[frame.role])

    def visible(self, frame):
        packet = decode(self.raw(frame))
        system, user = packet["messages"]
        self.assertEqual(system["content"], self.prompts[frame.role])
        context = decode(user["content"])
        self.assertEqual(context["task"], frame.task_id)
        self.assertEqual(encode(context["data"]["project"]), encode(self.project))
        return context, {t["function"]["name"]: t["function"]["parameters"] for t in packet.get("tools", ())}

    def call(self, frame, name, args, *, sequence=None):
        result = use_tool(self.session, self.access, self.roles[frame.role], name, args, frame.turn,
                          frame.task_id, frame.objective, self.session.status, sequence=sequence)
        return {"name": name, "result": result}


class CommissionTurns(NativeTurns):
    def test_each_specialist_keeps_only_the_other_authorized_tools_after_reading(self):
        self.start(parse(decode(EXAMPLE.read_bytes())))
        for role in ("Analyst", "Topology", "Layout"):
            with self.subTest(role=role):
                first = self.child(role, commission_review=True)
                initial, tools = self.visible(first)
                self.assertEqual(fingerprint(initial["data"]), PROJECT)
                self.assertIn("read_commission", tools)
                record = self.call(first, "read_commission", {})
                current = self.current(first, record)
                context, remaining = self.visible(current)
                self.assertEqual(context["data"], initial["data"])
                self.assertEqual(context["versions"], initial["versions"])
                self.assertEqual(context["receipts"], [dict(name="read_commission", status="ok", revision=1,
                                 versions={"project": 1, "revision": 0}, published={})])
                self.assertEqual(remaining.keys(), tools.keys() - {"read_commission"})
                self.assertEqual(self.visible(self.current(current))[1], remaining)
                with self.assertRaisesRegex(Denied, "tool_denied"):
                    self.call(current, "read_commission", {})
                self.assertEqual(self.visible(self.child(role, commission_review=True))[1], tools)
        self.assertEqual(self.session.status(), {"revision": 1, "attempts": 0, "versions": {"project": 1}})

    def test_same_effective_analyst_request_still_stops_before_the_fourth_debit(self):
        self.start(parse(decode(EXAMPLE.read_bytes())))
        child = self.child("Analyst")
        for seq, frame in enumerate((self.parent, child), 1):
            self.assertEqual(reserve_request(self.session, frame.role, fingerprint(seq), self.raw(frame)), seq)
        record = self.call(child, "read_commission", {}, sequence=2)
        current = self.current(child, record)
        self.assertEqual(reserve_request(self.session, child.role, fingerprint(3), self.raw(current)), 3)
        with self.assertRaisesRegex(Denied, "no_progress"):
            reserve_request(self.session, child.role, fingerprint(4), self.raw(current))
        end = self.db.read_terminal("local")
        self.assertEqual(end["stop"], dict(role="Analyst", reason="no_progress", same_as=3, refused_sequence=4))
        self.assertEqual((end["terminal"], end["attempts"], end["versions"]), ("blocked", 3, {"project": 1}))
        self.assertTrue(all(step["delivery"] == "not_sent" for step in end["steps"]))

    def test_denied_or_stale_read_does_not_consume_the_first_success(self):
        self.start(specimen())
        child = self.child("Analyst")
        denied = Permissions({"Analyst": ("audit_program",)}, False)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            use_tool(self.session, denied, self.roles[child.role], "read_commission", {}, child.turn,
                     child.task_id, child.objective, self.session.status)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.call(self.parent, "request_revision", {})
        result = self.call(child, "audit_program", program() | {"project_version": 1})
        self.assertEqual(result["result"]["published"], {"draft": 1})
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.call(child, "read_commission", {})
        current = self.current(child, result)
        self.assertIn("read_commission", self.visible(current)[1])
        success = self.call(current, "read_commission", {})
        self.assertIsNone(success["result"]["error"])
        self.assertNotIn("read_commission", self.visible(self.current(current, success))[1])

    def test_dictionary_choices_are_transient_and_can_be_queried_again(self):
        self.start(specimen())
        child = self.child("Topology", commission_review=True)
        queried = self.current(child, self.call(child, "prediction_dictionary", {}))
        choices = self.visible(queried)[0]["receipts"][0]["choices"]
        self.assertEqual(set(choices), {"type", "level", "known", "scope", "functional_zone"})
        read = self.current(queried, self.call(queried, "read_commission", {}))
        context, tools = self.visible(read)
        self.assertNotIn("choices", context["receipts"][0])
        self.assertIn("prediction_dictionary", tools)
        again = self.current(read, self.call(read, "prediction_dictionary", {}))
        self.assertEqual(self.visible(again)[0]["receipts"][0]["choices"], choices)
        self.assertNotIn("read_commission", self.visible(again)[1])

    def test_unsatisfied_load_returns_issue_codes_without_a_draft_or_private_details(self):
        self.start(specimen())
        child = self.child("Analyst")
        read = self.current(child, self.call(child, "read_commission", {}))
        args = program() | {"project_version": 1}
        args["rooms"][0]["positions"] = 1
        record = self.call(read, "audit_program", args)
        self.assertEqual({item["code"]: item["shortfall"] for item in record["result"]["output"]["issues"]},
                         {"hourly_shortage": 4, "daily_shortage": 32})
        failed = self.current(read, record)
        context, actions = self.visible(failed)
        self.assertEqual(context["receipts"], [dict(name="audit_program", category="unbalanced_program",
                         issues=["hourly_shortage", "daily_shortage"], revision=1, published={},
                         remaining=2, details=[
                             dict(path="basis.departments[0].daily", code="daily_shortage", shortfall=32),
                             dict(path="basis.departments[0].first_peak", code="hourly_shortage", shortfall=4)])])
        self.assertEqual(context["data"], {"project": self.project})
        self.assertEqual(context["versions"]["draft"], 0)
        self.assertEqual(actions.keys(), {"audit_program"})

    def test_changed_commission_correction_draft_and_brief_have_distinct_evidence(self):
        self.start(specimen())
        child = self.child("Analyst")
        record = self.call(child, "read_commission", {})
        current = self.current(child, record)
        context, tools = self.visible(current)
        self.assertEqual(tools.keys(), {"audit_program"})
        for field in tools["audit_program"]["required"]:
            self.assertIn(field, self.prompts["Analyst"])
        args = program() | {"project_version": context["versions"]["project"]}
        omitted = {k: v for k, v in args.items() if k != "assumptions"}
        correction = validate_action("audit_program", omitted, tools, self.access, "Analyst", child.task_id)
        corrected = self.current(current, record, feedback=correction)
        invalid, allowed = self.visible(corrected)
        self.assertEqual(invalid["validation"]["issues"], [{"path": "assumptions", "kind": "required"}])
        self.assertEqual(invalid["receipts"], context["receipts"])
        self.assertEqual(allowed, tools)
        self.assertNotIn("draft", invalid["data"])
        draft = self.call(corrected, "audit_program", args)
        audited = self.current(corrected, draft)
        visible, remaining = self.visible(audited)
        self.assertEqual(remaining.keys(), {"audit_program", "journey_stations", "publish_brief"})
        self.assertEqual(remaining["audit_program"], tools["audit_program"])
        self.assertEqual(visible["data"]["draft"], args)
        self.assertEqual(visible["receipts"][0]["published"], {"draft": 1})
        self.assertEqual(visible["versions"]["brief"], 0)
        self.assertNotIn("audit", visible["data"]["draft"])
        version = visible["versions"]["draft"]
        stops = self.call(audited, "journey_stations", {"draft_version": version})
        stations = self.current(audited, stops)
        station_view, actions = self.visible(stations)
        self.assertEqual(actions, remaining)
        self.assertEqual(station_view["receipts"][0]["stations"], visible["receipts"][0]["stations"])
        brief = self.call(stations, "publish_brief", dict(draft_version=version, journeys=[
            dict(id="visit", actor="patient", stops=["l", "r"])]))
        released, _ = self.visible(self.current(stations, brief))
        self.assertEqual(released["receipts"][0]["published"], {"brief": 1})
        self.assertEqual(released["versions"]["brief"], 1)
        self.assertNotIn("brief", released["data"])
        self.assertEqual(self.session.status()["versions"], {"project": 1, "draft": 1, "brief": 1})
