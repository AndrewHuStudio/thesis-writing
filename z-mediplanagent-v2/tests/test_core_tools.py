"""Exercise registered V2 tools directly. No generated model messages."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agents.analyst import role as analyst
from core.authority import Permissions
from core.data import Denied
from core.engine import describe, use_tool
from core.runtime import first_messages, task_context, validate_action
from core.validation import InvalidArguments, validate_call
from core.store import Journal
from test_agents_program import program


class ToolBoundary(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(directory.cleanup)
        self.db = Journal(Path(directory.name) / "test.sqlite")
        root = Path(__file__).resolve().parents[1]
        self.initial = json.loads((root / "examples/commission.json").read_bytes())
        self.initial["project"]["commission"] = "应提供接诊、等候。"
        self.job = self.db.begin("one", "first", "run", 0, self.initial, 8)
        self.allowed = Permissions({"Analyst": tuple(t.name for t in analyst.tools)}, False)
        self.plan = program() | {"project_version": 1}
        self.publish = {"draft_version": 1, "journeys": [
            {"id": "visit", "actor": "patient", "stops": ["l", "r"]}]}

    def invoke(self, name, args, view=None):
        view = view or self.job.snapshot(analyst.reads, analyst.writes)
        return use_tool(self.job, self.allowed, analyst, name, args, view, "work", "策划", self.job.status)

    def test_real_analyst_publication_and_revision(self):
        prior = self.job.snapshot(analyst.reads, analyst.writes)
        self.assertEqual(self.invoke("audit_program", self.plan)["published"], {"draft": 1})
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.invoke("audit_program", self.plan, prior)
        self.assertEqual(self.invoke("publish_brief", self.publish)["published"], {"brief": 1})
        view = self.job.snapshot(("brief",), ("revision",))
        self.assertEqual(view.data["brief"]["rooms"], self.plan["rooms"])
        self.job.publish(view, {"revision": {"ref": view.versions["brief"]}})
        self.assertEqual(self.invoke("audit_program", self.plan)["published"], {"draft": 2})
        self.assertEqual(self.job.provenance("draft")["dependencies"], {"project": 1})
        self.assertEqual(self.job.provenance("draft")["history"]["revision"], 1)
        remaining = self.job.snapshot(("brief", "revision", "draft"), ())
        self.assertEqual(set(remaining.data), {"draft"})
        self.assertEqual(self.invoke("publish_brief", self.publish)["error"], "stale_version")
        self.assertEqual(self.invoke("publish_brief", self.publish | {"draft_version": 2})
                         ["published"], {"brief": 2})

    def test_permissions_for_single_parallel_and_resume(self):
        with self.assertRaisesRegex(Denied, "parallel_denied"):
            self.allowed.check("Analyst", ["read_commission", "audit_program"])
        with self.assertRaisesRegex(Denied, "role_denied"):
            self.allowed.check("Layout", [])
        with self.assertRaisesRegex(Denied, "invalid_arguments"):
            self.invoke("audit_program", {})
        self.job.close()
        self.job = self.db.begin("one", "second", "resume", 1, self.initial, 2)
        self.allowed = Permissions({"Analyst": ("read_commission",)}, True)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.invoke("audit_program", self.plan)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.allowed.check("Analyst", ["read_commission", "audit_program"])
        result = self.invoke("read_commission", {})
        self.assertEqual(result["output"]["project"], self.initial["project"])
        self.assertEqual(self.job.status()["attempts"], 0)

    def test_safe_feedback_from_real_tool(self):
        del self.plan["basis"]["departments"][0]["hours"]
        self.plan["rooms"][1]["access"] = ["private-unrecognized-value"]
        self.plan["private-unknown-field"] = "anything"
        with self.assertRaisesRegex(Denied, "invalid_arguments") as caught:
            self.invoke("audit_program", self.plan)
        issues = caught.exception.issues
        self.assertIn({"path": "basis.departments[0].hours", "kind": "required"}, issues)
        self.assertIn({"path": "rooms[1].access[0]", "kind": "enum"}, issues)
        self.assertNotIn("private", json.dumps(issues))
        self.assertEqual(self.job.status(), {"revision": 1, "attempts": 0, "versions": {"project": 1}})
        with self.assertRaisesRegex(Denied, "invalid_arguments") as required:
            self.invoke("audit_program", {})
        self.assertIn({"path": "project_version", "kind": "required"}, required.exception.issues)

    def test_child_diagnostics_are_local_without_explicit_scope(self):
        schemas = {tool.name: tool.schema for tool in analyst.tools}
        with self.assertRaises(InvalidArguments):
            validate_action("audit_program", {}, schemas, self.allowed, "Analyst", "child")
        permitted = Permissions(self.allowed.tools, False, "role_context_tools_same_role_validation")
        diagnostic = validate_action("audit_program", {}, schemas, permitted, "Analyst", "child")
        view = self.job.snapshot(analyst.reads, analyst.writes)
        details = task_context("核算", view, "Analyst", "child", diagnostic)["validation"]
        self.assertEqual(details, {"error": "invalid_arguments", "issues": diagnostic.issues})
        for role, task in (("Lead", "child"), ("Analyst", "other")):
            with self.assertRaisesRegex(Denied, "wrong_feedback_scope"):
                task_context("核算", view, role, task, diagnostic)
        with self.assertRaisesRegex(Denied, "role_denied"):
            validate_action("audit_program", {}, schemas, permitted, "Lead", "child")
        with self.assertRaisesRegex(Denied, "tool_denied"):
            validate_action("undeclared", {}, schemas, permitted, "Analyst", "child")
        self.assertEqual(self.job.status()["attempts"], 0)
        self.assertEqual(self.job.status()["revision"], 1)

    def test_diagnostics_limits_and_sensitive_fields(self):
        fields = {k: {"type": "number"} for k in ["api_key", "secret", *[f"item_{n}" for n in range(30)]]}
        with self.assertRaises(InvalidArguments) as error:
            validate_call({"type": "object", "properties": fields, "required": list(fields)}, {})
        issues = error.exception.issues
        self.assertEqual(len(issues), 8)
        self.assertNotIn("secret", json.dumps(issues))
        self.assertNotIn("api_key", json.dumps(issues))
        self.assertTrue(all(len(i["path"]) <= 96 for i in issues))

    def test_native_delegation_scope_and_child_context(self):
        from app.launch import assemble

        roles, _, prompts = assemble()
        allowed = Permissions({"Lead": ("delegate",), "Analyst": ("read_commission",)}, False)
        definitions = describe(roles["Lead"], allowed.tools)
        self.assertEqual(len(definitions), 1)
        params = definitions[0]["function"]["parameters"]
        self.assertEqual(params["properties"]["role"]["enum"], ["Analyst"])
        with self.assertRaisesRegex(Denied, "role_denied"):
            validate_action("delegate", {"role": "Topology", "goal": "组织"}, {"delegate": params},
                            allowed, "Lead", "root")
        for name in allowed.tools:
            role = roles[name]
            view = self.job.snapshot(role.reads, role.writes)
            context = task_context(self.initial["project"]["commission"], view, name, "work")
            messages = first_messages(prompts[name], context)
            self.assertEqual(messages[0]["content"], prompts[name])
            self.assertEqual(json.loads(messages[1]["content"])["data"], self.initial)
        self.assertEqual(self.job.status()["attempts"], 0)
