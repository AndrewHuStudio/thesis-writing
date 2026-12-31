"""Agent retrieval keeps exact references separate from related review prompts."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from agents.knowledge import find_evidence, read_evidence, record_decision
from infrastructure.data import Denied
from services import knowledge_index

ROOT = Path(__file__).resolve().parents[1] / "knowledge"


class RetrievalBoundary(unittest.TestCase):
    def test_ambiguous_or_unavailable_source_does_not_trigger_a_broader_query(self):
        for reason in ("ambiguous_reference", "index_changed"):
            with patch.object(knowledge_index, "search", side_effect=Denied(reason)) as lookup:
                message, update = find_evidence.func(state={}, query="无障碍 轮椅")
                self.assertIsNone(update)
                self.assertNotIn("关联", message)
                self.assertEqual(lookup.call_count, 1)


@unittest.skipUnless((ROOT / "source/indexes/retrieval.sqlite3").is_file()
                     and (ROOT / "runtime/active.json").is_file(), "local professional library not installed")
class InstalledRetrieval(unittest.TestCase):
    def test_query_without_full_match_yields_only_labelled_reviewed_leads(self):
        query = "无障碍 轮椅 回转 通道"
        self.assertEqual(knowledge_index.search(query, kind="clause"), [])
        reply, update = find_evidence.func(state={}, query=query, kind="clause")
        self.assertTrue(update, reply)
        rows = json.loads(reply)
        self.assertLessEqual(len(rows), 4)
        self.assertTrue(all(r["kind"] == "clause" and "部分" in r["match"] for r in rows))
        hit = next(row for row in rows if "回转" in row["hint"])
        ref = hit["ref"]
        state = dict(update, role="analyst", brief={"rooms": [{"id": "public"}]})
        for row in update["references"]:
            self.assertNotIn(row["id"], reply)
            self.assertNotIn(row["version"], reply)
            self.assertFalse(row["read_by"])
            self.assertNotIn(knowledge_index.read(row["id"])["text"], reply)
        _, recorded = record_decision.func(state=state, ref=ref, target="public",
                                             status="adopt", effect="review_item", reason="核查服务空间")
        self.assertIsNone(recorded)
        reading, _ = read_evidence.func(state=state, ref=ref)
        self.assertEqual(json.loads(reading)["interpretation"], hit["hint"])

    def test_exact_results_include_useful_readings_and_keep_stable_numbers(self):
        reply, state = find_evidence.func(state={}, query="无障碍", kind="clause")
        rows = json.loads(reply)
        self.assertEqual(len(rows), 4)
        self.assertIn("hint", rows[0])
        self.assertNotIn("match", rows[0])
        second, _ = find_evidence.func(state=state, query="无障碍", kind="clause")
        self.assertEqual(second, reply)

    def test_reference_source_and_type_restrictions_are_not_relaxed(self):
        for query, kind in [("无障碍 轮椅 5.2.5", "clause"), ("GB 51039-2014 无障碍 轮椅 回转 通道", None),
                            ("建筑防火通用规范 轮椅 回转 通道", None), ("无障碍 轮椅 回转 通道", "room")]:
            with self.subTest(query=query):
                self.assertEqual(knowledge_index.search(query, kind=kind), [])
                reply, update = find_evidence.func(state={}, query=query, kind=kind)
                self.assertIsNone(update, reply)
