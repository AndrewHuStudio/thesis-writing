"""Local-only structured evidence. No model, network or design run."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from infrastructure.data import Denied
from services import knowledge_index


class Library(unittest.TestCase):
    def test_missing_index_is_not_a_search_miss(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(Denied):
                knowledge_index.search("门诊", root=Path(folder))

    def test_reject_changed_index_before_opening_database(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            indexes = root / "source/indexes"
            indexes.mkdir(parents=True)
            (indexes / "retrieval.sqlite3").write_bytes(b"unexpected")
            (indexes.parent / "SHA256SUMS").write_text("0" * 64 + "  indexes/retrieval.sqlite3\n")
            with self.assertRaisesRegex(Denied, "index_changed"):
                knowledge_index.search("门诊", root=root)


ROOT = Path(__file__).resolve().parents[1] / "knowledge"


@unittest.skipUnless((ROOT / "source/indexes/retrieval.sqlite3").is_file()
                     and (ROOT / "runtime/active.json").is_file(),
                     "local professional library not installed")
class InstalledLibrary(unittest.TestCase):
    def test_find_and_reread_complete_clause_across_pages(self):
        hits = knowledge_index.search("GB 51039-2014 第 5.2.5 条")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertRegex(hit["id"], "^[a-p]{64}$")
        self.assertEqual(hit["document"], "综合医院建筑设计标准")
        self.assertEqual(hit["kind"], "clause")
        self.assertEqual(hit["pages"], [26, 27])
        self.assertEqual(hit["scope"], "body")
        self.assertEqual(hit["title"], "5.2.5")
        self.assertIn("治疗室", hit["text"])
        self.assertEqual(knowledge_index.read(hit["id"]), hit)

    def test_search_prioritizes_body_over_specialty_atlas(self):
        hits = knowledge_index.search("治疗室")
        self.assertEqual(len(hits), 4)
        self.assertTrue(all(hit["kind"] == "clause" and hit["scope"] == "body" for hit in hits))
        hits = knowledge_index.search("无障碍 卫生间", kind="clause")
        self.assertTrue(hits)
        for hit in hits:
            self.assertEqual(hit["kind"], "clause")
            self.assertIn("卫生间", hit["text"])
            self.assertIn("无障碍", hit["text"] + hit["document"])
        self.assertEqual(knowledge_index.search("治疗室 在库无此项目"), [])

    def test_type_and_identifier_are_strict(self):
        self.assertEqual(knowledge_index.search("5.2.5", kind="room"), [])
        table, = knowledge_index.search("表 7.4.7", kind="table")
        self.assertEqual(table["document"], "建筑防火通用规范")
        self.assertFalse(table["normative"])
        self.assertEqual(knowledge_index.search("GB 51039-2014 第 2.0.5 条"), [])
        self.assertEqual(knowledge_index.search("ＧＢ５１０３９ 第５．７．３Ａ条")[0]["title"], "5.7.3A")
        room, = knowledge_index.search("R1010104", kind="room")
        self.assertEqual(room["scope"], "catalog")
        self.assertFalse(room["normative"])

    def test_distinguish_same_clause_number_in_different_sources(self):
        with self.assertRaisesRegex(Denied, "ambiguous_reference"):
            knowledge_index.search("1.0.1", limit=1)
        hit, = knowledge_index.search("建筑防火通用规范 第 1.0.1 条")
        self.assertEqual(hit["document"], "建筑防火通用规范")
        self.assertEqual(hit["edition"], "版次待核")
        self.assertFalse(hit["normative"])

    def test_drawing_observations_remain_unverified(self):
        hits = knowledge_index.search("双入口 急诊诊室", kind="drawing")
        self.assertTrue(hits)
        self.assertTrue(all(hit["kind"] == "drawing" and not hit["normative"] for hit in hits))
        self.assertTrue(any(hit["visual_unverified"] for hit in hits))

    def test_invalid_queries_and_stale_key(self):
        for query, kind, limit in [(" ", None, 1), ("a" * 121, "room", 1), ("诊室", "other", 1),
                                   ("诊室", None, True), ("诊室", None, 0)]:
            with self.assertRaises(Denied):
                knowledge_index.search(query, kind=kind, limit=limit)
        with self.assertRaisesRegex(Denied, "evidence_withdrawn"):
            knowledge_index.read("a" * 64)

    def test_exact_edition_no_prefix_or_other_source_matches(self):
        for query in ("GB 510 第5.2.5条", "GB 51039-2014（2023年版）第5.2.5条"):
            self.assertFalse(knowledge_index.search(query))
        hit, = knowledge_index.search("GB 51039-2014（2024年版）第5.2.5条")
        self.assertEqual(hit["title"], "5.2.5")
        with self.assertRaisesRegex(Denied, "ambiguous_reference"):
            knowledge_index.search("GB 51039-2014 GB 51134-2014 第5.2.5条")
        for hit in knowledge_index.search("建筑与市政工程无障碍通用规范"):
            self.assertEqual(hit["document"], "建筑与市政工程无障碍通用规范")

    def test_reject_mismatched_edition_or_transcription_on_reread(self):
        from services import knowledge
        key = knowledge_index.search("GB 51039-2014 5.2.5")[0]["id"]
        for field in ("edition", "transcription", "version"):
            catalog = knowledge.catalog()
            for report in catalog:
                if report["document"] == "综合医院建筑设计标准":
                    report[field] = "0" * 64
            with self.subTest(field=field), patch.object(knowledge, "catalog", return_value=catalog):
                with self.assertRaisesRegex(Denied, "catalog_mismatch"):
                    knowledge_index.read(key)

    def test_local_cli_finds_and_opens_an_entire_split_record(self):
        import subprocess
        import sys
        from infrastructure.data import decode

        def invoke(*args):
            proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", ".", "knowledge", *args],
                                  cwd=ROOT.parent, capture_output=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return decode(proc.stdout)
        found = invoke("find", "无障碍 3.6.1")
        self.assertEqual(found["attempts"], 0)
        hit, = found["hits"]
        self.assertNotIn("text", hit)
        row = invoke("inspect", hit["id"])
        self.assertEqual(row["attempts"], 0)
        self.assertEqual(row["evidence"]["pages"], [16, 17])
        self.assertIn("接待", row["evidence"]["text"])
        self.assertIn("low_counter", row["assessment"]["effects"])
