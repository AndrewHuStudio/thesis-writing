"""Public input and local entrypoint checks. No external effects."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from app.commission import parse
from core.data import Denied

ROOT = Path(__file__).resolve().parents[1]
ENV = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads((ROOT / "examples/commission.json").read_bytes())

    def test_real_input(self):
        project = self.sample["project"]
        self.assertEqual(parse(self.sample), project)
        site = project["layout_site"]
        grid = {"max_span": 6.5, "column_size": 0.35}
        custom = project | {"layout_site": site | {"column_grid": grid}}
        self.assertEqual(parse({"project": custom}), custom)
        for change in ({"commission": ""}, {"brief": {}}, {"grant": True},
                       {"layout_site": site | {"column_grid": {"max_span": True}}},
                       {"layout_site": site | {"units": "ft"}},
                       {"layout_site": site | {"entrances": []}},
                       {"layout_site": site | {"redline": [[0, 0]] * 3}}):
            with self.assertRaises(Denied):
                parse({"project": project | change})

    def test_cli_untrusted(self):
        for op in ("preflight", "run", "resume"):
            for value, reason in [(None, "authorization_required"), (True, "untrusted_host"),
                                  ({"signature": "not_approved"}, "untrusted_host")]:
                payload = self.sample if value is None else self.sample | {"authorization": value}
                result = subprocess.run([sys.executable, "-I", "-B", str(ROOT), op, "--stdin"],
                                        input=json.dumps(payload).encode(), stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, cwd=ROOT, timeout=25, env=ENV)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(json.loads(result.stderr), {"status": "refused", "reason": reason})
                self.assertEqual(result.stdout, b"")

    def test_clean_root(self):
        allowed = {"__main__.py", "README.md", ".gitignore", "requirements.txt", "AGENTS.md"}
        self.assertEqual([p.name for p in ROOT.iterdir() if p.is_file() and p.name not in allowed], [])
        self.assertFalse((ROOT / "__pycache__").exists())

    def test_independent_application_tree(self):
        from app.launch import version

        with TemporaryDirectory(dir=ROOT / "tests") as directory:
            clean = Path(directory)
            asset = Path("tools/assets/frequency.json")
            original = Path("examples/commission_five_specialties.json")
            sources = [ROOT / "__main__.py", ROOT / "requirements.txt",
                       ROOT / "examples/commission.json", ROOT / original, ROOT / asset]
            for folder in ("core", "app", "agents", "tools", "layout_engine", "prompts"):
                sources.extend((ROOT / folder).rglob("*.md" if folder == "prompts" else "*.py"))
            for source in sources:
                self.assertEqual(source.resolve(), source)
                target = clean / source.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read_bytes())
            run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", ".", "check"],
                                 capture_output=True, cwd=clean, timeout=30, env=ENV)
            self.assertEqual(run.returncode, 0, run.stderr)
            report = json.loads(run.stdout)
            self.assertEqual(report["status"], "offline_checked")
            self.assertEqual(report["build"], version())
            self.assertEqual(report["attempts"], 0)
            self.assertEqual(set(report["roles"]), {"Lead", "Analyst", "Topology", "Layout"})
            self.assertIn("delegate", report["roles"]["Lead"])
            self.assertFalse((clean / "workspace").exists())
            self.assertFalse(list(clean.rglob("__pycache__")))
            check = [sys.executable, "-I", "-B", "-X", "utf8", ".", "check"]
            named = subprocess.run([*check, "--example", "five-specialties"], capture_output=True,
                                   cwd=clean, timeout=30, env=ENV)
            via_stdin = subprocess.run([*check, "--stdin"], input=(clean / original).read_bytes(),
                                       capture_output=True, cwd=clean, timeout=30, env=ENV)
            self.assertEqual(named.returncode, 0, named.stderr)
            self.assertEqual(via_stdin.returncode, 0, via_stdin.stderr)
            self.assertEqual(json.loads(named.stdout), json.loads(via_stdin.stdout))
            self.assertEqual(json.loads(named.stdout)["build"], report["build"])
            self.assertEqual(json.loads(named.stdout)["attempts"], 0)
            self.assertFalse((clean / "workspace").exists())
            (clean / original).write_bytes((clean / original).read_bytes() + b" ")
            changed = subprocess.run([*check, "--example", "five-specialties"], capture_output=True,
                                     cwd=clean, timeout=30, env=ENV)
            self.assertEqual(changed.returncode, 2)
            self.assertEqual(json.loads(changed.stderr)["reason"], "example_changed")
            (clean / asset).write_bytes(b"{}")
            for reason in ("asset_mismatch", "asset_unavailable"):
                if reason == "asset_unavailable":
                    (clean / asset).unlink()
                result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", ".", "check"],
                                        capture_output=True, cwd=clean, timeout=30, env=ENV)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(json.loads(result.stderr)["reason"], reason)
                self.assertFalse((clean / "workspace").exists())
