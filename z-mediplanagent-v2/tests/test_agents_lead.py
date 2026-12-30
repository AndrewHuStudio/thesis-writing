"""Offline Lead requests and native tool boundaries. No model responses or transport."""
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
from core.provider import body
from core.runtime import delegate_frame, prepare_turn, validate_action
from core.store import Journal
from test_agents_program import program
from test_app_original import EXAMPLE, PROJECT
from test_core_outbound import specimen


class LeadCommission(unittest.TestCase):
    def setUp(self):
        original = decode(EXAMPLE.read_bytes())
        self.assertEqual(fingerprint(original), PROJECT)
        self.project = parse(original)
        self.roles, names, self.prompts = assemble()
        self.access = Permissions(names, False)
        tmp = TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="test_agents_")
        self.addCleanup(tmp.cleanup)
        journal = Journal(Path(tmp.name) / "lead.sqlite")
        self.session = journal.begin("unit", "one", "run", 0, original, 1)
        self.addCleanup(self.session.close)
        self.task = uuid4().hex
        self.goal = self.project["commission"]

    def lead(self, receipts=(), *, task=None):
        return prepare_turn(self.roles, self.prompts, self.session, self.access, "Lead",
                            self.goal, task or self.task, receipts)

    def request(self, frame):
        wire = policies(self.roles, self.prompts, self.access, self.project,
                        reads=self.session.reads)[frame.role]
        raw = body(MODEL, frame.messages, frame.definitions, policy=wire)
        request = decode(raw)
        visible = decode(request["messages"][1]["content"])
        self.assertEqual(visible["task"], frame.task_id)
        self.assertEqual(visible["goal"], frame.objective)
        self.assertEqual(fingerprint(visible["data"]), PROJECT)
        self.assertEqual(visible["versions"]["project"], 1)
        return visible, {t["function"]["name"]: t["function"]["parameters"] for t in request["tools"]}

    def read(self, frame):
        result = use_tool(self.session, self.access, self.roles[frame.role], "read_commission", {},
                          frame.turn, frame.task_id, frame.objective, self.session.status)
        self.assertIsNone(result["error"])
        self.assertEqual(result["published"], {})
        self.assertEqual(result["output"]["versions"]["project"], 1)
        self.assertEqual(encode(result["output"]["project"]), encode(self.project))
        return {"name": "read_commission", "result": result}

    def after_read(self, parent):
        return self.lead([self.read(parent)], task=parent.task_id)

    def test_only_commission_reads_are_scoped_to_project_and_revision(self):
        tracked = {(name, tool.name): tool.once_per_version for name, role in self.roles.items()
                   for tool in role.tools if tool.once_per_version}
        self.assertEqual(tracked, {(name, "read_commission"): ("project", "revision") for name in self.roles})

    def test_read_once_preserves_the_commission_and_all_other_allowed_actions(self):
        parent = self.lead()
        initial, tools = self.request(parent)
        self.assertEqual(initial["goal"], self.project["commission"])
        self.assertNotIn("receipts", initial)
        self.assertIn("read_commission", tools)
        self.assertTrue({"delegate", "report_blocked"} <= tools.keys())
        self.assertNotIn("request_revision", tools)
        current, available = self.request(self.after_read(parent))
        self.assertNotIn("read_commission", available)
        self.assertEqual(available, {k: v for k, v in tools.items() if k != "read_commission"})
        with self.assertRaisesRegex(Denied, "tool_denied"):
            validate_action("read_commission", {}, available, self.access, "Lead", self.task)
        self.assertEqual(current["data"], initial["data"])
        self.assertEqual(current["versions"], initial["versions"])
        self.assertEqual(current["receipts"], [dict(name="read_commission", status="ok",
                                                   versions={"project": 1, "revision": 0},
                                                   revision=1, published={})])
        _, following = self.request(self.lead())
        self.assertEqual(following, available)
        _, fresh = self.request(self.lead(task=uuid4().hex))
        self.assertEqual(fresh, tools)

    def test_authorized_analyst_gets_the_same_version_with_or_without_prior_read(self):
        goals = delegation_goals(self.roles["Lead"], self.access.tools)
        args = {"role": "Analyst", "goal": goals["Analyst"][0]}
        for prior_read in (False, True):
            with self.subTest(prior_read=prior_read):
                parent = self.lead(task=uuid4().hex)
                if prior_read:
                    parent = self.after_read(parent)
                _, tools = self.request(parent)
                self.assertIn("Analyst", tools["delegate"]["properties"]["role"]["enum"])
                child = delegate_frame(self.roles, self.prompts, self.session, self.access, parent, args)
                self.assertEqual(child.role, args["role"])
                self.assertEqual(child.parent_id, parent.task_id)
                self.assertNotEqual(child.task_id, parent.task_id)
                context, allowed = self.request(child)
                self.assertEqual(context["goal"], args["goal"])
                self.assertNotIn("receipts", context)
                self.assertNotIn("delegate", allowed)
                self.assertIn("read_commission", allowed)
                self.assertIn("audit_program", allowed)
                self.read(child)
        self.assertEqual(self.session.status(), {"revision": 1, "attempts": 0, "versions": {"project": 1}})

    def test_missing_authority_cannot_be_inferred_from_the_prompt(self):
        goals = delegation_goals(self.roles["Lead"], self.access.tools)
        args = {"role": "Analyst", "goal": goals["Analyst"][0]}
        base = ("read_commission", "report_blocked")
        for scope, error in (({"Lead": (*base, "delegate"), "Topology": ("read_commission",)}, "role_denied"),
                             ({"Lead": base, "Analyst": ("read_commission",)}, "tool_denied")):
            self.access = Permissions(scope, False)
            parent = self.after_read(self.lead(task=uuid4().hex))
            _, tools = self.request(parent)
            self.assertEqual(tools.keys(), set(scope["Lead"]) - {"read_commission"})
            self.assertIn("report_blocked", tools)
            if "delegate" in tools:
                self.assertNotIn("Analyst", tools["delegate"]["properties"]["role"]["enum"])
            with self.assertRaisesRegex(Denied, error):
                delegate_frame(self.roles, self.prompts, self.session, self.access, parent, args)


class DelegateReceipts(unittest.TestCase):
    def test_lead_prompt_matches_wire_status_and_current_publications(self):
        # Use the small calculation fixture separately from the approved commission.
        roles, names, prompts = assemble()
        access = Permissions(names, False)
        project = specimen()
        tmp = TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="test_agents_")
        self.addCleanup(tmp.cleanup)
        session = Journal(Path(tmp.name) / "transfer.sqlite").begin("sample", "one", "run", 0,
                                                                    {"project": project}, 1)
        self.addCleanup(session.close)
        wire = policies(roles, prompts, access, project, reads=session.reads)["Lead"]
        parent = prepare_turn(roles, prompts, session, access, "Lead", project["commission"], uuid4().hex)
        goal = delegation_goals(roles["Lead"], access.tools)["Analyst"][0]
        child = delegate_frame(roles, prompts, session, access, parent, {"role": "Analyst", "goal": goal})
        published = {}
        for name, args, status, expected in (
            ("read_commission", {}, "no_publication", {}),
            ("audit_program", program() | {"project_version": 1}, "published", {"draft": 1}),
            ("publish_brief", dict(draft_version=1, journeys=[dict(id="v", actor="patient", stops=["l", "r"])]),
             "published", {"draft": 1, "brief": 1}),
        ):
            with self.subTest(tool=name):
                role = roles[child.role]
                result = use_tool(session, access, role, name, args, session.snapshot(role.reads, role.writes),
                                  child.task_id, child.objective, session.status)
                self.assertIsNone(result["error"])
                published.update(result["published"])
                # Project the child identity and actual tool publications, without model output.
                reference = dict(role=child.role, task=child.task_id, published=dict(published))
                frame = prepare_turn(roles, prompts, session, access, "Lead", parent.objective, parent.task_id,
                                     receipts=[dict(name="delegate", result=reference)])
                system, user = decode(body(MODEL, frame.messages, frame.definitions, policy=wire))["messages"]
                context = decode(user["content"])
                self.assertEqual(context["receipts"], [dict(name="delegate", role=child.role,
                                 task=child.task_id, status=status, published=expected)])
                if "brief" in expected:
                    self.assertEqual(set(context["data"]), {"project", "brief"})
                    self.assertEqual(context["data"]["brief"]["rooms"], program()["rooms"])
                    self.assertEqual(context["data"]["brief"]["draft_version"], expected["draft"])
                else:
                    self.assertEqual(set(context["data"]), {"project", *expected})
                for key, version in expected.items():
                    self.assertEqual(context["versions"][key], version)
                self.assertIn(context["receipts"][0]["status"], system["content"])
                self.assertNotIn("returned", system["content"])
        self.assertEqual(session.status()["attempts"], 0)
