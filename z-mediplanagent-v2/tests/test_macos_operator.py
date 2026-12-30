"""Exercise a signed, isolated release. Never acquire provider keys or send a request."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from app.cli import ROOT
from app.launch import launch
from core.data import Denied, decode, encode
from core.host import deployment_status
from deployment import operator_host as operator
from test_core_outbound import specimen


def survey():
    text = "委托门诊设计。设置诊室1间。"
    payload = specimen() | {"commission": text, "source_sha256": sha256(text.encode()).hexdigest()}
    payload["layout_site"] = dict(units="m", redline=[[0, 0], [20, 0], [20, 20], [0, 20], [0, 0]],
                                  buildable=[[2, 2], [17, 2], [17, 16], [2, 16], [2, 2]],
                                  entrances=[dict(id="ref_1", role="suggested", point=[10, 1])])
    return {"project": payload}


class SignedVerification(TestCase):
    def test_verify_cli_uses_a_new_bound_release_without_activating_a_job(self):
        payload = survey()
        review = launch("check", payload, design=True)
        source = deployment_status()
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "deployment", "verify", "--stdin"],
                                cwd=ROOT, input=encode(payload), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        checked = decode(result.stdout)
        self.assertEqual(checked["status"], "preflight_checked")
        self.assertEqual(checked["outbound"], review["outbound"])
        self.assertEqual(set(checked["outbound"]), {"Lead", "Analyst", "Topology", "Layout"})
        self.assertTrue(checked["temporary"])
        self.assertFalse(checked["admitted"])
        self.assertEqual(checked["attempts"], 0)
        self.assertEqual(checked["project"], review["project"])
        self.assertNotEqual(checked["build"], review["build"])
        self.assertEqual(deployment_status(), source)
        self.assertNotIn("signature", checked)
        self.assertNotIn(payload["project"]["commission"], str(checked))

    def test_verify_refuses_a_tampered_signature_and_cleans_up_without_fetching_credentials(self):
        invoke = operator.invoke
        visited = []

        def tamper(target, action, data):
            self.assertEqual(action, "preflight")
            self.assertFalse((target / "state").exists())
            self.assertEqual({p.name for p in target.iterdir()}, {"release"})
            visited.append(target)
            altered = deepcopy(data)
            altered["authorization"]["scope"]["decision"] += "x"
            return invoke(target, action, altered)

        with patch.object(operator, "invoke", tamper), patch.object(operator, "settings",
                side_effect=AssertionError("verify must not consult provider settings")), patch.object(
                operator, "open_install", side_effect=AssertionError("must not use an installed issuer")):
            with self.assertRaisesRegex(Denied, "invalid_authorization"):
                operator.verify(survey())
        self.assertEqual(len(visited), 1)
        self.assertFalse(visited[0].parent.exists())


@skipUnless(sys.platform == "darwin", "macOS encrypted operator store")
class MacOperator(TestCase):
    def setUp(self):
        directory = TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(directory.cleanup)
        self.target = Path(directory.name) / "workspace" / "私人安装"
        self.payload = survey()
        self.review = launch("check", self.payload, design=True)

    def test_persistent_installs_are_private_reusable_and_protected_against_changes(self):
        with patch("deployment.macos_vault.keychain_key", return_value=b"t" * 32):
            installed = operator.install(self.target, self.review, design=True)
            self.assertEqual(installed["attempts"], 0)
            saved = self.target / "operator.enc"
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.target.stat().st_mode & 0o777, 0o700)
            first = operator.open_install(self.target)
            self.assertNotIn(first["issuer"].encode(), saved.read_bytes())
            self.assertNotIn(b"t" * 32, saved.read_bytes())
            with patch.object(operator, "settings", return_value=(operator.ENDPOINT, None)):
                checked = operator.request(self.target, "preflight", self.payload, 0, None, autonomous=True)
            self.assertFalse(checked["admitted"])
            self.assertEqual(checked["outbound"], self.review["outbound"])
            self.assertFalse((self.target / "state").exists())
            with self.assertRaisesRegex(Denied, "already_installed"):
                operator.install(self.target, self.review, design=True)
            with self.assertRaisesRegex(Denied, "project_already_started"):
                operator.add_project(self.target, self.review, design=True)
            other = launch("check", {"project": specimen()}, design=True)
            operator.add_project(self.target, other, design=True)
            secondary = operator.open_install(self.target / other["project"])
            self.assertEqual(first["issuer"], secondary["issuer"])
            self.assertNotEqual(first["job"], secondary["job"])
            with patch("deployment.macos_vault.keychain_key", return_value=b"w" * 32):
                with self.assertRaisesRegex(Denied, "operator_unlock_failed"):
                    operator.open_install(self.target)
            saved.chmod(0o644)
            with self.assertRaisesRegex(Denied, "unsafe_install"):
                operator.open_install(self.target)
            saved.chmod(0o600)
            manifest = self.target / "release/core/host.json"
            manifest.write_bytes(manifest.read_bytes() + b" ")
            with self.assertRaisesRegex(Denied, "release_changed"):
                operator.open_install(self.target)

    def test_keychain_denial_never_creates_a_plaintext_fallback_or_partial_install(self):
        with patch("deployment.macos_vault.keychain_key", side_effect=Denied("keychain_unavailable")):
            with self.assertRaisesRegex(Denied, "keychain_unavailable"):
                operator.install(self.target, self.review, design=True)
        self.assertFalse(self.target.exists())

    def test_invalid_review_never_creates_a_keychain_item(self):
        self.review["scope_preview"]["parallel"] = True
        with patch("deployment.macos_vault.keychain_key", side_effect=AssertionError("unexpected write")):
            with self.assertRaisesRegex(Denied, "review_changed"):
                operator.install(self.target, self.review, design=True)
        self.assertFalse(self.target.exists())
