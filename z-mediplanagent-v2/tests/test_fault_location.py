"""Guard diagnostics use only trusted categories and tool schema names."""
from unittest.mock import patch
from types import SimpleNamespace
from time import time

from core.authority import Permissions, validate
from core.budget import PauseRequested
from core.data import Denied, encode
from core.store import Journal
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_tools_medigraph import semantics
from test_core_outbound import specimen
from test_core_resume import ProtocolCase, call, missing_draft


class FaultLocation(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.project = specimen()
        self.goal = self.project["commission"]
        self.grant = Permissions({"Lead": ("delegate", "report_blocked"), "Layout": ("read_commission", "solve_layout")},
                                 False, "role_context_tools_same_role_validation", autonomous=True)

    def usage(self):
        return Journal(self.path).usage("job")

    def test_wrong_identity_and_invalid_disclosure_policy_are_distinct(self):
        host = SimpleNamespace(subject="local", endpoint="unit", model="unit")
        scope = dict(job="job", decision="grant", action="run", revision=0, subject="local",
                     project="project", build="build", endpoint="unit", model="unit", expires=int(time())+60,
                     disclosure="role_context_and_tools", limit=None, autonomous=True, parallel=False,
                     tools={"Lead": ["delegate"], "Layout": ["solve_layout"]})
        for change, code in ((dict(subject="other"), "wrong_scope"),
                             (dict(disclosure="post_everything"), "disclosure_denied")):
            with self.subTest(change=change), self.assertRaisesRegex(Denied, code):
                validate(host, scope | change, "run", "project", "build", self.catalog)

    def test_sensitive_tool_argument_is_localized_without_recording_it(self):
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program", "publish_brief"),
                                  "Topology": ("predict_access", "publish_topology"), "Layout": ("solve_layout",)},
                                 False, "role_context_tools_same_role_validation", autonomous=True)
        secret = "contact@example.invalid"
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.run_round(None, [self.delegate()], [call("audit_program", **capacity(2))],
                           [call("publish_brief", **trip("l", "r"))], [self.delegate("Topology")],
                           [call("predict_access", brief_version=1, method="Frequency", spaces=semantics())],
                           [call("publish_topology", **organization())], [self.delegate("Layout")],
                           [call("solve_layout", brief_version=1, topology_version=1, rationale=secret)])
        usage = self.usage()
        self.assertEqual(usage["steps"][-1]["diagnostic"], dict(
            category="disclosure", stage="tool_arguments", field="rationale", kind="restricted"))
        terminal = Journal(self.path).read_terminal("job")
        self.assertEqual(terminal["versions"], dict(project=1, draft=1, brief=1, predictions=1, topology=1))
        self.assertEqual((usage["terminal"], usage["attempts"]), ("blocked", 8))
        self.assertNotIn(secret.encode(), encode([usage, terminal]))

    def test_denied_tool_never_appears_as_a_schema_error_or_leaks_its_name(self):
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.run_round(None, [call("private_unlisted_tool")])
        step, = self.usage()["steps"]
        self.assertEqual(step["diagnostic"], dict(category="authorization", stage="tool_access"))
        self.assertEqual(step["tools"], [])
        self.assertNotIn("private_unlisted_tool", str(self.usage()))

    def test_publication_before_dependencies_cannot_reveal_nested_fields(self):
        self.grant = Permissions({"Lead": ("delegate",),
                                  "Topology": ("read_commission", "read_predictions", "publish_topology")},
                                 False, "role_context_tools_same_role_validation", autonomous=True)
        proposal = organization()
        proposal["links"][0]["reason"] = "private@example.invalid"
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.run_round(None, [self.delegate("Topology")], [call("publish_topology", **proposal)])
        self.assertNotIn("publish_topology", self.inputs[-1][2])
        usage = self.usage()
        self.assertEqual(usage["steps"][-1]["diagnostic"], dict(category="authorization", stage="tool_access"))
        self.assertEqual((usage["terminal"], usage["attempts"]), ("blocked", 2))
        self.assertNotIn("private@example.invalid", str(usage))
        self.assertNotIn("private@example.invalid", str(Journal(self.path).read_terminal("job")))

    def test_nested_tool_rejection_identifies_only_the_declared_member(self):
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program", "publish_brief"),
                                  "Topology": ("predict_access", "publish_topology")},
                                 False, "role_context_tools_same_role_validation", autonomous=True)
        proposal = organization()
        proposal["links"][0]["reason"] = "private@example.invalid"
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.run_round(None, [self.delegate()], [call("audit_program", **capacity(2))],
                           [call("publish_brief", **trip("l", "r"))], [self.delegate("Topology")],
                           [call("predict_access", brief_version=1, method="Frequency", spaces=semantics())],
                           [call("publish_topology", **proposal)])
        self.assertIn("publish_topology", self.inputs[-1][2])
        usage = self.usage()
        step = usage["steps"][-1]
        self.assertEqual(step["diagnostic"], dict(category="disclosure", stage="tool_arguments",
                                                  field="links[].reason", kind="restricted"))
        self.assertEqual((usage["terminal"], usage["attempts"]), ("blocked", 6))
        self.assertNotIn("private@example.invalid", str(usage))
        self.assertNotIn("private@example.invalid", str(Journal(self.path).read_terminal("job")))

    def test_schema_error_and_business_rejection_are_separate(self):
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program",)},
                                 False, "role_context_tools_same_role_validation", autonomous=True)
        invalid = call("audit_program", **dict(capacity(2), project_version="invalid"))
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(3, [self.delegate()], [invalid], [missing_draft()])
        _, schema, business = self.usage()["steps"]
        self.assertEqual(schema["diagnostic"], dict(category="arguments", stage="tool_arguments",
                                                    field="project_version", kind="type"))
        self.assertEqual(business["diagnostic"], dict(category="business", stage="tool_result"))
        self.assertEqual(business["reason"], "missing_dependency")

    def test_disclosure_failure_before_debit_is_not_blame_on_the_previous_tool(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(1, [self.delegate("Layout")])
        with patch("core.disclosure.Disclosure.messages", side_effect=Denied("disclosure_denied")):
            with self.assertRaisesRegex(Denied, "disclosure_denied"):
                self.run_round(None)
        usage = self.usage()
        self.assertEqual((usage["attempts"], usage["steps"][0]["outcome"]), (1, "delegated"))
        self.assertEqual(usage["monitor"]["failure"], "disclosure_denied")
        self.assertEqual(usage["stop"], dict(role="Layout", reason="disclosure_denied",
                                             diagnostic=dict(category="disclosure", stage="outbound")))
        self.assertEqual(usage["stop"], Journal(self.path).read_terminal("job")["stop"])

    def test_an_untrusted_field_is_never_an_error_label(self):
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(1, [call("report_blocked", reason="尚无成果", leaked_field="unlisted_value")])
        step, = self.usage()["steps"]
        self.assertEqual(step["diagnostic"]["field"], "$")
        self.assertNotIn("leaked_field", str(step))
        self.assertNotIn("unlisted_value", str(step))

    def test_tool_result_retains_only_verified_issue_codes(self):
        from dataclasses import replace
        from test_agents_batches import staged
        self.grant = replace(self.grant, tools={"Lead": ("delegate",), "Analyst": ("audit_program",)})
        program, rooms = staged()
        program["rooms"] = rooms
        program["basis"]["scope"][0]["source"] = "非原文的说明文字"
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(2, [self.delegate()], [call("audit_program", **program)])
        report = self.usage()
        self.assertEqual(report["steps"][-1]["diagnostic"]["issues"], ["missing_evidence"])
        self.assertNotIn("非原文的说明文字", str(report))
