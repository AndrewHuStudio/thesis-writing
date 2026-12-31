"""Disclosure and applicability checks against the optional, local-only library."""
from pathlib import Path
import unittest

from services.knowledge_facts import interpret


class Projection(unittest.TestCase):
    def test_untrusted_fields_cannot_form_a_claim_or_escape(self):
        marker = "unsafe.echo/path.pdf"
        for kind in ("clause", "room", "drawing", "section", "table", "page_context", marker, []):
            row = dict(kind=kind, version=marker, title=marker, pages=[1], document=marker,
                       text=marker + " 低位 轮椅 回转", normative=True, scope="body",
                       clause_status="transcribed", edition=marker, visual_unverified=False)
            result = interpret(row)
            self.assertEqual(set(result), {"kind", "interpretation", "effects"})
            self.assertNotIn(marker, str(result))
            self.assertEqual(result["effects"], [])
            self.assertNotEqual(result["kind"], "clause")

    def test_non_body_never_generates_effects(self):
        for kind, scope, status, expected in [
            ("clause", "commentary", "transcribed", "context"),
            ("clause", "body", "deleted", "withdrawn"),
            ("drawing", "body", None, "illustration"),
            ("page_context", "body", None, "context"),
            ("table", "body", None, "table"),
        ]:
            with self.subTest(kind=kind, scope=scope):
                result = interpret(dict(kind=kind, scope=scope, clause_status=status))
                self.assertEqual(result["kind"], expected)
                self.assertFalse(result["effects"])


ROOT = Path(__file__).resolve().parents[1] / "knowledge"


@unittest.skipUnless((ROOT / "source/indexes/retrieval.sqlite3").is_file()
                     and (ROOT / "runtime/active.json").is_file(), "local professional library not installed")
class LocalInterpretations(unittest.TestCase):
    @staticmethod
    def clause(title, document="建筑与市政工程无障碍通用规范"):
        from services.knowledge_index import search
        row, = search(f"{document} 第 {title} 条", kind="clause")
        return row

    def test_low_counter_and_its_approach_are_distinct(self):
        for title, effect in [("3.6.1", "low_counter"), ("3.6.3", "turning_clearance")]:
            with self.subTest(title=title):
                row = self.clause(title)
                result = interpret(row)
                self.assertEqual(result["kind"], "clause")
                self.assertEqual(result["effects"], [effect])
                self.assertIn("版次待核", result["interpretation"])
                self.assertIn("复核", result["interpretation"])
                for field in ("document", "title", "version", "id", "text"):
                    self.assertNotIn(row[field], str(result))
                result["effects"].clear()
                self.assertEqual(interpret(row)["effects"], [effect])

    def test_same_words_other_source_or_changed_evidence_do_not_license_a_fact(self):
        row = self.clause("3.6.1")
        self.assertEqual(row["pages"], [16, 17])
        for key, value in (("version", "0" * 64), ("pages", [16]), ("pages", [16.0, 17]),
                           ("title", "3.6.2"), ("scope", "commentary"), ("text", row["text"] + "unsafe"),
                           ("kind", "table"), ("clause_status", "deleted"), ("visual_unverified", True),
                           ("normative", True), ("edition", "unsafe"), ("text", ["unsafe"])):
            with self.subTest(key=key):
                result = interpret(dict(row, **{key: value}))
                self.assertNotIn("unsafe", str(result))
                self.assertNotEqual(result["kind"], "clause")
                self.assertFalse(result["effects"])

    def test_doors_require_the_right_measurement_and_scope(self):
        for title, feature in [("2.5.4", "手动"), ("2.5.5", "自动"), ("2.5.7", "摆动")]:
            result = interpret(self.clause(title))
            self.assertEqual(result["kind"], "clause")
            self.assertIn(feature, result["interpretation"])
            self.assertFalse(result["effects"])

    def test_hospital_body_needs_facility_check_and_specialty_filter(self):
        general = interpret(self.clause("5.2.3", "GB 51039-2014"))
        self.assertEqual(general["kind"], "clause")
        self.assertIn("综合医院", general["interpretation"])
        self.assertIn("候诊", general["interpretation"])
        self.assertFalse(general["effects"])
        specialty = interpret(self.clause("5.2.5", "GB 51039-2014"))
        self.assertEqual(specialty["kind"], "specialized")
        self.assertFalse(specialty["effects"])

    def test_specialty_atlas_has_no_generic_effect(self):
        from services.knowledge_index import search
        for keyword in ("吞咽", "助浴"):
            hits = search(keyword, kind="room")
            self.assertTrue(hits)
            result = interpret(hits[0])
            self.assertEqual(result["kind"], "specialized")
            self.assertFalse(result["effects"])
            self.assertNotIn(hits[0]["title"], str(result))

    def test_guide_atlas_and_illustrations_are_not_clauses(self):
        from services.knowledge_index import search
        for query, category, expected in [("候诊", "section", "guide"), ("R1010104", "room", "atlas"),
                                          ("候诊", "drawing", "illustration")]:
            with self.subTest(category=category):
                hits = search(query, kind=category, limit=1)
                self.assertTrue(hits)
                result = interpret(hits[0])
                self.assertEqual(result["kind"], expected)
                self.assertFalse(result["effects"])
                self.assertNotIn(hits[0]["title"], str(result))

    def test_related_clauses_cannot_be_used_for_counter_or_approach(self):
        for title in ("3.1.2", "3.2.3", "3.6.4"):
            result = interpret(self.clause(title))
            self.assertEqual(result["kind"], "clause")
            self.assertFalse(result["effects"])
        result = interpret(self.clause("3.6.2"))
        self.assertEqual(result["kind"], "unreviewed_clause")
        self.assertFalse(result["effects"])

    def test_infection_control_prompts_are_review_only(self):
        for title, topic in [("8.1.1", "手卫生"), ("10.1", "转运"), ("10.3", "收集")]:
            result = interpret(self.clause(title, "医疗机构门急诊医院感染管理标准"))
            self.assertEqual(result["kind"], "clause")
            self.assertIn(topic, result["interpretation"])
            self.assertIn("版次待核", result["interpretation"])
            self.assertFalse(result["effects"])
