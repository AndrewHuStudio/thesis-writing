"""Check the restricted model inputs without a publisher, credential or request."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

from app.launch import version
from core.authority import _permissions
from core.data import Denied, decode, encode, fingerprint
from core.host import MODEL
from core.provider import preview
from test_core_resume import ProtocolCase, call
from test_gap_stop import grant
from shared.knowledge import ROOT, read_many, search


APP = Path(__file__).resolve().parents[1]


def check(payload, *args):
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", ".", "check", "--stdin", *args],
                            cwd=APP, input=encode(payload), capture_output=True, timeout=30,
                            env={k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ})
    return result.returncode, result.stdout or result.stderr


@unittest.skipUnless((ROOT / "active.json").is_file(), "private local literature not imported")
class WaitReview(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.query = "编制床位数与日门诊量"
        hits = search(self.query)
        if not hits:
            self.skipTest("required edition is absent")
        self.key = hits[0]["id"]
        self.payload = dict(project=self.project)
        self.options = ("--wait-evidence", self.key)
        self.review = grant([self.key]) | dict(stop_after="wait_for_user")
        self.grant = _permissions(self.review, self.catalog)

    def test_cli_matches_real_preview_and_cannot_authorize_or_disclose_contents(self):
        code, raw = check(self.payload, *self.options)
        self.assertEqual(code, 0, raw)
        result = decode(raw)
        self.assertFalse(result["authorized"])
        self.assertEqual(result["attempts"], 0)
        self.assertEqual(result["outbound"], preview(self.roles, self.prompts, self.grant, self.project))
        self.assertEqual(result["roles"], {"Lead": ["delegate"],
                                          "Analyst": ["read_commission", "search_knowledge"]})
        self.assertEqual(result["scope_preview"], self.review | dict(model=MODEL, build=version(),
                                                                    project=fingerprint(self.payload)))
        self.assertNotIn("signature", result)
        self.assertNotIn(self.goal.encode(), raw)
        self.assertNotIn(read_many([self.key])[self.key]["text"].encode(), raw)

    def test_repeat_and_withdrawn_references_are_refused_without_widening_the_review(self):
        for args, reason in ((self.options * 2, "invalid_scope"),
                             (("--wait-evidence", "a" * 64), "evidence_withdrawn")):
            with self.subTest(reason=reason):
                code, raw = check(self.payload, *args)
                self.assertEqual(code, 2)
                self.assertEqual(decode(raw), {"status": "refused", "reason": reason})

    def test_planning_requires_an_explicit_tool_grant(self):
        code, raw = check(self.payload, *self.options, "--plan-demand")
        self.assertEqual(code, 0, raw)
        result = decode(raw)
        self.assertEqual(result["scope_preview"]["tools"]["Analyst"],
                         [*self.review["tools"]["Analyst"], "plan_demand"])
        self.assertNotIn("plan_demand", result["roles"]["Analyst"])
        self.assertNotIn("publish_brief", result["scope_preview"]["tools"]["Analyst"])

    def test_review_with_supplement_binds_both_digests_and_rejects_restricted_content(self):
        extra = [dict(version=2, text="内科日量64。")]
        code, raw = check(self.payload | dict(supplements=extra), *self.options)
        self.assertEqual(code, 0, raw)
        scope = decode(raw)["scope_preview"]
        self.assertEqual(scope["project"], fingerprint(self.payload))
        self.assertEqual(scope["supplements"], fingerprint(extra))
        self.assertNotIn(extra[0]["text"].encode(), raw)
        extra[0]["text"] = "联系人姓名"
        code, raw = check(self.payload | dict(supplements=extra), *self.options)
        self.assertEqual(code, 2)
        self.assertEqual(decode(raw)["reason"], "disclosure_denied")

    def test_search_and_read_gates_survive_pauses_without_cached_ids_or_transcripts(self):
        from core.store import Journal
        for action in (self.delegate(), call("search_knowledge", query=self.query),
                       call("read_evidence", id=self.key)):
            with self.assertRaisesRegex(Denied, "limit_reached"):
                self.run_round(1, [action])
            with Journal(self.path).transaction() as db:
                payload, = db.execute("SELECT payload FROM continuations WHERE job='job'").fetchone()
            self.assertNotIn(self.key.encode(), payload)
            self.assertNotIn(self.goal.encode(), payload)
        self.run_round(1, [call("report_planning_gaps", gaps=["hours"])])
        self.assertNotIn("read_evidence", self.inputs[1][2])
        self.assertIn("read_evidence", self.inputs[2][2])
        self.assertNotIn("report_planning_gaps", self.inputs[2][2])
        self.assertIn("report_planning_gaps", self.inputs[3][2])
        self.assertNotIn("read_evidence", self.inputs[3][2])
        self.assertNotIn("search_knowledge", self.inputs[3][2])
        status = Journal(self.path).usage("job")
        self.assertEqual((status["attempts"], status["state"]), (4, "waiting_user"))
        self.assertEqual(status["feedback"]["gaps"], ["hours"])
