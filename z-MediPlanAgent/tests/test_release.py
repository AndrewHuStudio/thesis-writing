import shutil
import tempfile
import unittest
from pathlib import Path

from release import ROOT, activate, digest


class ReleaseTests(unittest.TestCase):
    def test_versioned_kernel_and_legacy_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp)
            version = activate(dist)
            folder = dist / "releases" / version
            for source in (ROOT / "backend/kernel").glob("*.py"):
                self.assertEqual((folder / "kernel" / source.name).read_bytes(), source.read_bytes())
            stage = dist / "old"
            stage.mkdir()
            for name in ("api.py", "index.html"):
                shutil.copyfile(folder / name, stage / name)
            old = digest(stage)
            stage.rename(dist / "releases" / old)
            self.assertEqual(activate(dist, old), old)
            with (folder / "kernel/lead.py").open("ab") as file:
                file.write(b"\n")
            with self.assertRaisesRegex(ValueError, "checksum"):
                activate(dist, version)
            self.assertEqual((dist / "active").read_text(), old)
