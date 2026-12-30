"""Exercise the reviewed four-role installation without sending model requests."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.cli import ROOT
from app.launch import assemble, launch
from core.authority import design_review
from core.data import Denied, decode
from core.disclosure import policies
from core.host import MODEL
from core.provider import body
from core.runtime import first_messages
from test_core_outbound import specimen
from test_wait_review import check


class DesignAccess(unittest.TestCase):
    def setUp(self):
        self.payload = {"project": specimen()}

    def test_explicit_design_preview_is_narrow_and_unsigned(self):
        self.assertNotIn("scope_preview", launch("check", self.payload))
        review = launch("check", self.payload, design=True)
        scope = review["scope_preview"]
        self.assertFalse(review["authorized"])
        self.assertEqual(review["attempts"], 0)
        self.assertTrue(scope["repair"])
        self.assertFalse(scope["parallel"])
        self.assertFalse(scope.get("stop_after"))
        self.assertFalse(scope.get("evidence"))
        self.assertEqual(scope["disclosure"], "role_context_tools_same_role_validation")
        self.assertEqual(set(review["outbound"]), {"Lead", "Analyst", "Topology", "Layout"})
        self.assertTrue({"delegate", "request_revision", "inspect_candidate", "select_candidate",
                         "return_for_revision", "report_blocked"} <= set(scope["tools"]["Lead"]))
        self.assertFalse({"inspect_candidate", "select_candidate", "return_for_revision"}
                         & set(review["roles"]["Lead"]))
        for role, tool in (("Analyst", "publish_brief"), ("Topology", "publish_topology"),
                           ("Layout", "solve_layout")):
            self.assertTrue({"discuss", tool} <= set(scope["tools"][role]))
            self.assertFalse({"delegate", "select_candidate"} & set(scope["tools"][role]))
        self.assertIn("predict_access", scope["tools"]["Topology"])
        self.assertFalse({"search_knowledge", "read_evidence"} & set(scope["tools"]["Analyst"]))
        self.assertFalse({"job", "expires", "limit", "decision", "endpoint"} & scope.keys())

    def test_design_requires_site_and_cannot_be_combined_with_wait(self):
        text = "独立委托"
        with self.assertRaisesRegex(Denied, "site_required"):
            launch("check", {"project": dict(commission=text, source_sha256=sha256(text.encode()).hexdigest())},
                   design=True)
        with self.assertRaisesRegex(Denied, "invalid_action"):
            launch("check", self.payload, design=True, wait_evidence=["a"*64])
        with self.assertRaisesRegex(Denied, "invalid_action"):
            launch("run", self.payload, design=True)

    def test_design_cli_checks_both_commissions_and_rejects_private_material(self):
        for sample, count in (("commission_consultation.json", 4), ("commission_eye_clinic.json", 6)):
            payload = decode((ROOT / "examples" / sample).read_bytes())
            code, raw = check(payload, "--design")
            self.assertEqual(code, 0, raw)
            result = decode(raw)
            self.assertEqual(result["requirements"]["hard"], count)
            self.assertEqual(result["requirements"]["unresolved"], 0)
            self.assertEqual(result["requirements"]["conflicts"], 0)
            self.assertNotIn(payload["project"]["commission"], str(result))
            self.assertFalse(result["authorized"])
            self.assertEqual(result["attempts"], 0)
        self.payload["project"]["commission"] = "联系人 test@example.org"
        code, raw = check(self.payload, "--design")
        self.assertEqual(code, 2)
        self.assertEqual(decode(raw), {"status": "refused", "reason": "disclosure_denied"})
        self.assertEqual(check(self.payload, "--design", "--wait-evidence", "a"*64)[0], 2)

    def test_serial_design_delivers_commission_without_offering_a_redundant_read(self):
        roles, catalog, prompts = assemble()
        _, grant = design_review(catalog)
        project = self.payload["project"]
        for name, policy in policies(roles, prompts, grant, project).items():
            context = dict(goal=project["commission"], task="a"*32, versions={"project": 1},
                           data={"project": project})
            messages = first_messages(prompts[name], context)
            request = decode(body(MODEL, messages, policy.tools, policy=policy))
            visible = decode(request["messages"][1]["content"])
            self.assertEqual(visible["data"]["project"], project)
            self.assertIs(request["parallel_tool_calls"], False)
            self.assertNotIn("read_commission", [t["function"]["name"] for t in request["tools"]])
            self.assertIn("最多调用一个工具", visible["tool_policy"])
        with self.assertRaisesRegex(Denied, "parallel_denied"):
            grant.check("Topology", ["prediction_dictionary", "predict_access"])

    @unittest.skipUnless(os.name == "nt", "local operator uses Windows DPAPI")
    def test_install_rechecks_profile_and_signed_preflight_has_no_debit(self):
        from deployment.operator_host import ENDPOINT, install, request
        review = launch("check", self.payload, design=True)
        with TemporaryDirectory(dir=ROOT / "workspace") as tmp:
            target = Path(tmp) / "isolated"
            with self.assertRaisesRegex(Denied, "review_changed"):
                install(target, review)
            for edit in (dict(parallel=True), dict(repair=False), dict(evidence=["a"*64]),
                         dict(stop_after="brief"), dict(disclosure="role_context_and_tools")):
                changed = deepcopy(review)
                changed["scope_preview"].update(edit)
                with self.subTest(edit=edit), self.assertRaisesRegex(Denied, "review_changed"):
                    install(target, changed, design=True)
            changed = deepcopy(review)
            changed["scope_preview"]["tools"]["Layout"].append("delegate")
            with self.assertRaisesRegex(Denied, "review_changed"):
                install(target, changed, design=True)
            self.assertFalse(target.exists())
            installed = install(target, review, design=True)
            with patch("deployment.operator_host.settings", return_value=(ENDPOINT, None)):
                with self.assertRaisesRegex(Denied, "invalid_limit"):
                    request(target, "preflight", self.payload, 0, None)
                monitored = request(target, "preflight", self.payload, 0, None, autonomous=True)
                self.assertIs(monitored["autonomous"], True)
                self.assertEqual(monitored["attempts"], 0)
                self.assertEqual(monitored["outbound"], review["outbound"])
                result = request(target, "preflight", self.payload, 0, None, token_pause=5000)
                self.assertEqual(result["build"], installed["build"])
                self.assertEqual(result["outbound"], review["outbound"])
                self.assertFalse(result["admitted"])
                self.assertFalse((target / "state").exists())
                with self.assertRaisesRegex(Denied, "wrong_project"):
                    request(target, "preflight", {"project": {}}, 0, None, token_pause=5000)
