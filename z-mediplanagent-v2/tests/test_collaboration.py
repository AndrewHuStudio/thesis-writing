"""Public event summaries and receipt counts must stay separate from private inputs."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

from research.collaboration import export


class LocalReport(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.task = Path(temp.name) / "runs" / "example"
        self.task.mkdir(parents=True)
        self.output = Path(temp.name) / "timeline.html"
        self.db = self.task / "requests.sqlite"
        self.state = dict(
            commission="PRIVATE_INPUT", issues=[], role="layout", status="paused", turn=2,
            events=[
                dict(turn=1, role="lead", action="transfer", target="layout", note="核对 <R04>",
                     issue="门位待核", resolved=[], versions={}),
                dict(turn=1, role="operator", action="feedback", note="PRIVATE_INPUT"),
                dict(turn=2, role="layout", action="transfer", target="lead", note="已查看",
                     issue="", resolved=["Q1"], versions={}),
            ])
        (self.task / "result.json").write_text(json.dumps(self.state))
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE ds1_requests(thread_id, turn, role, status, answer, digest)")
            answer = dict(usage_metadata=dict(input_tokens=1000, output_tokens=20, total_tokens=1020),
                          content="PRIVATE_MODEL_CONTENT", additional_kwargs={"private": "PRIVATE_EXTRA"})
            conn.executemany("INSERT INTO ds1_requests VALUES (?,?,?,?,?,?)", [
                (name, turn, role, "ok", json.dumps(answer).encode(), f"PRIVATE_DIGEST_{turn}")
                for name, turn, role in [("example", 1, "lead"), ("example", 2, "layout"), ("other", 1, "lead")]
            ])

    def test_replay_without_request_parts(self):
        audit = self.task.parent / "audit.json"
        audit.write_text(json.dumps([
            dict(thread_id="example", digest="PRIVATE_DIGEST_1", turn=1, role="lead",
                 fields=["委托", "PRIVATE_FIELD"], tools=["transfer"],
                 receipts=0, bytes=1234, matches=[False, True], changes=["空间 22 → 19 <核对>"]),
            dict(thread_id="example", digest="PRIVATE_DIGEST_2", turn=2, role="layout",
                 fields=["brief"], tools=["solve"],
                 receipts=1, bytes=9812, matches=[True, False], changes=["PRIVATE_CHANGE"]),
        ]))
        original = {p: p.read_bytes() for p in self.task.iterdir()}
        export(self.task, self.output, audit)
        page = self.output.read_text()
        for phrase in ("2,040", "Q1", "标记关闭", "人工反馈", "核对 &lt;R04&gt;", "重建一致", "重建不符",
                       "空间 22 → 19 &lt;核对&gt;"):
            self.assertIn(phrase, page)
        for phrase in ("PRIVATE_", "9,812", "<R04>"):
            self.assertNotIn(phrase, page)
        self.assertEqual(original, {p: p.read_bytes() for p in self.task.iterdir()})
        with self.assertRaises(FileExistsError):
            export(self.task, self.output)

    def test_new_manifest_and_empty_usage(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE request_parts(thread_id, turn, manifest)")
            manifest = dict(schema=1, fields=["未决问题"], tools=["transfer", "PRIVATE_TOOL"],
                            bytes=9090, receipts=1, hashes={"system": "PRIVATE_HASH"})
            conn.execute("INSERT INTO request_parts VALUES ('example', 1, ?)", (json.dumps(manifest).encode(),))
            conn.execute("UPDATE ds1_requests SET status='delivery_unknown', answer=NULL WHERE turn=2")
            conn.execute("INSERT INTO ds1_requests VALUES ('example',3,'lead','provider_http_503',NULL,'d3')")
        export(self.task, self.output)
        page = self.output.read_text()
        for phrase in ("9,090", "发送清单", "送达未明 ·", "服务失败 ·", "1,020"):
            self.assertIn(phrase, page)
        self.assertNotIn("PRIVATE_", page)
        with self.assertRaises(ValueError):
            export(self.task, self.task / "new.html")

    def test_reject_unrelated_receipt_even_with_matching_flag(self):
        audit = self.task.parent / "audit.json"
        row = dict(turn=1, role="lead", thread_id="example", digest="PRIVATE_DIGEST_1",
                   fields=["委托"], tools=["transfer"], receipts=0, bytes=1234, matches=[True])
        for key, value in (("thread_id", "other"), ("digest", "fake"), ("turn", 88), ("role", "layout")):
            with self.subTest(key=key):
                output = self.output.with_name(f"{key}.html")
                audit.write_text(json.dumps([row | {key: value}]))
                with self.assertRaises(ValueError):
                    export(self.task, output, audit)
                self.assertFalse(output.exists())

    def test_reopening_preserves_id_and_answer_history(self):
        self.state["events"][-1]["answers"] = {"Q1": "已查看"}
        self.state["events"].append(dict(turn=3, role="lead", action="transfer", target="layout",
                                         note="请重核门位", reopen=["Q1"]))
        self.state["turn"] = 3
        self.state["issues"] = [dict(id="Q1", source="lead", target="layout", problem="门位待核")]
        (self.task / "result.json").write_text(json.dumps(self.state))
        export(self.task, self.output)
        page = self.output.read_text()
        for phrase in ("第 2 轮 · 已答复", "第 3 轮 · 原编号退修", "Q1 · 原编号退修", "未解决"):
            self.assertIn(phrase, page)
        self.assertNotIn("Q3", page)

    def test_referral_keeps_original_asker_and_updates_responsibility(self):
        self.state["events"][-1].update(refer=["Q1"], resolved=[], target="analyst")
        self.state["events"].append(dict(turn=3, role="lead", action="transfer", target="analyst",
                                         note="继续核查", rulings={"Q1": "按委托 <A> 逐项核查"}))
        self.state.update(turn=3, issues=[dict(id="Q1", source="lead", target="analyst",
                                              owner="analyst", problem="门位待核")])
        (self.task / "result.json").write_text(json.dumps(self.state))
        export(self.task, self.output)
        page = self.output.read_text()
        for phrase in ("Lead → Analyst", "责任人　Analyst", "原编号改派", "总设计师裁决", "按委托 &lt;A&gt;"):
            self.assertIn(phrase, page)
        self.assertNotIn("按委托 <A>", page)
