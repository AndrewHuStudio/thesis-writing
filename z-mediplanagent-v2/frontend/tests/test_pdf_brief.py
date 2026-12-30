"""The upload adapter and native intake must review the same table and site."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

from pypdf import PdfWriter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from app.commission import intake
from app.launch import launch
from frontend.dev import inspect_sources
from test_pdf_commission import document, line
from test_source_intake import drawing, polyline


class PdfBrief(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name).resolve()
        self.pdf = self.directory / "0.pdf"
        self.pdf.write_bytes(document(
            "10 240 300 100 re S 10 290 m 310 290 l S 160 240 m 160 340 l S\n"
            + line(15, 316, "Room") + line(170, 316, "Number")
            + line(15, 271, "Consultation") + line(170, 271, "12")))

    def inspect(self, role, *others):
        files = [dict(role=role, path=str(self.pdf)), *others]
        return inspect_sources.inspect(files, "", self.directory)

    def test_pdf_table_and_survey_reach_the_same_review_as_direct_intake(self):
        site = self.directory / "1.dxf"
        site.write_bytes(drawing(
            polyline("SITE", [(0, 0), (90, 0), (90, 80), (0, 80)]),
            polyline("OP-LIMIT", [(20, 25), (72, 25), (72, 41), (20, 41)]),
            polyline("ENTRANCE", [(30, 22), (34, 22), (32, 24.5)])))
        original = intake(self.pdf, site)
        self.assertIn("Room\tNumber\nConsultation\t12", original["project"]["commission"])
        with patch.object(inspect_sources, "launch", wraps=launch) as check:
            result = self.inspect("brief", dict(role="site", path=str(site)))
        self.assertEqual([item["state"] for item in result["items"]], ["read", "read"])
        self.assertEqual(check.call_args.args[1], original)
        direct = launch("check", original, design=True)
        self.assertEqual(result["check"]["project"], direct["project"])
        self.assertEqual(direct["attempts"], 0)
        self.assertFalse((self.directory / "0.txt").exists())

    def test_reference_and_drawing_do_not_become_commissions(self):
        for role in ("site", "reference"):
            result = self.inspect(role)
            self.assertEqual(result["items"][0]["state"], "reference")
            self.assertIn("Consultation", result["items"][0]["preview"])
            self.assertNotIn("project", result["check"])

    def test_encryption_and_page_limit_are_checked_before_reading(self):
        for count, reason in ((1, "已加密"), (101, "100 页")):
            writer = PdfWriter()
            for _ in range(count):
                writer.add_blank_page(100, 100)
            if count == 1:
                writer.encrypt("test-only")
            writer.write(self.pdf)
            result = self.inspect("brief")
            self.assertEqual(result["check"]["state"], "blocked")
            self.assertIn(reason, result["items"][0]["detail"])


if __name__ == "__main__":
    main()
