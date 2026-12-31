"""Evidence binding and consumption through native tools. No network or model."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from infrastructure.data import Denied
from services.knowledge import search


class Library(unittest.TestCase):
    def test_no_catalog(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as folder:
            with self.assertRaisesRegex(Denied, "knowledge_unavailable"):
                search("门诊", root=Path(folder))
