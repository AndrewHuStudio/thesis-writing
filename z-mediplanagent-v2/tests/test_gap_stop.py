"""Local validation and native tool transactions only. No model messages or transport."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import unittest

from app.commission import parse
from app.launch import assemble
from shared.requirements import bind
from core import runtime
from core.authority import Permissions, _permissions
from core.data import Denied, decode, encode, fingerprint
from core.disclosure import knowledge_projection, policies, text_issue
from core.engine import use_tool
from core.handoff import delegation_goals
from core.host import MODEL
from core.provider import body, preview, reserve_request
from core.receipts import ReadOnlyJournal
from core.store import Journal
from shared.knowledge import ROOT, catalog, evidence_id, excerpt, locator, read_many, records, search, validate_segment


def grant(ids):
    return dict(disclosure="role_context_and_tools", parallel=False, stop_after="gaps", evidence=list(ids),
                tools={"Lead": ["delegate"], "Analyst": ["read_commission", "search_knowledge",
                                                         "read_evidence", "report_planning_gaps"]})


class PermissionsTest(unittest.TestCase):
    def test_no_locator_or_content_cannot_be_authorized_by_hash_alone(self):
        info = dict(version="a"*64, pages=3)
        segment = dict(page=1, offset=0, kind="text", scope="body", title="", text="门诊")
        for change in (dict(offset=-1), dict(page=4), dict(page=False), dict(offset=None),
                       dict(text=""), dict(text="  "), dict(title=" "), dict(text="长"*481)):
            row = segment | change
            with self.subTest(bad=list(change)), self.assertRaisesRegex(Denied, "invalid_evidence"):
                validate_segment(info, row, evidence_id(info, row))

    def test_only_explicit_minimal_gap_scope(self):
        _, catalog, _ = assemble()
        valid = grant(["a" * 64])
        self.assertEqual(_permissions(valid, catalog).stop_after, "gaps")
        for change in (dict(evidence=[]), dict(parallel=True), dict(stop_after="brief"),
                       dict(repair=True), dict(tools=valid["tools"] | {"Topology": []}),
                       dict(tools=valid["tools"] | {"Lead": ["delegate", "select_candidate"]}),
                       dict(tools=valid["tools"] | {"Analyst": valid["tools"]["Analyst"] + ["publish_brief"]}),
                       dict(tools=valid["tools"] | {"Analyst": ["report_planning_gaps"]})):
            with self.subTest(change=change), self.assertRaises(Denied):
                _permissions(valid | change, catalog)


@unittest.skipUnless((ROOT / "active.json").is_file(), "private local literature not imported")
class GapStop(unittest.TestCase):
    def setUp(self):
        self.roles, self.catalog, self.prompts = assemble()
        text = "内科、外科门诊。"
        self.project = parse({"project": dict(commission=text, source_sha256=sha256(text.encode()).hexdigest())})
        missing = bind(self.project, 1)["unprovided"]
        self.gaps = sorted(set.intersection(*(set(v) for v in missing.values())))
        self.query = "编制床位数与日门诊量"
        hits = search(self.query)
        if not hits:
            self.skipTest("required edition is absent")
        self.key = hits[0]["id"]
        tmp = TemporaryDirectory(dir=ROOT.parent)
        self.addCleanup(tmp.cleanup)
        self.db = Journal(Path(tmp.name) / "local.sqlite")

    def start(self, access, limit=10):
        self.access = access
        self.session = self.db.begin("local", "unit", "run", 0, {"project": self.project}, limit)
        self.addCleanup(self.session.close)
        self.wires = policies(self.roles, self.prompts, access, self.project, reads=self.session.reads)
        self.parent = runtime.prepare_turn(self.roles, self.prompts, self.session, access,
                                           "Lead", self.project["commission"], uuid4().hex)
        goal, = delegation_goals(self.roles["Lead"], access.tools)["Analyst"]
        self.frame = runtime.delegate_frame(self.roles, self.prompts, self.session, access, self.parent,
                                            dict(role="Analyst", goal=goal))

    def raw(self):
        return body(MODEL, self.frame.messages, self.frame.definitions, policy=self.wires["Analyst"])

    def tool(self, name, args, seq=None):
        f = self.frame
        result = use_tool(self.session, self.access, self.roles["Analyst"], name, args, f.turn, f.task_id,
                          f.objective, self.session.status, sequence=seq)
        return dict(name=name, result=result)

    def advance(self, record):
        f = self.frame
        self.frame = runtime.prepare_turn(self.roles, self.prompts, self.session, self.access, "Analyst",
                                          f.objective, f.task_id, [record], parent_id=f.parent_id)
        return decode(decode(self.raw())["messages"][1]["content"])["receipts"][0]

    def test_untitled_native_receipts(self):
        hits = search("用于协助老")
        another = next(r for r in hits if r["title"] == "")
        keys = (self.key, another["id"])
        self.start(Permissions({k: tuple(v) for k, v in grant(keys)["tools"].items()}, False, evidence=keys))
        for query, key in zip((self.query, "用于协助老"), keys):
            with self.subTest(query=query):
                search_result = self.advance(self.tool("search_knowledge", {"query": query}))
                hit = next(h for h in search_result["hits"] if h["id"] == key)
                self.assertNotIn("title", hit)
                original = read_many([key])[key]
                item = self.advance(self.tool("read_evidence", {"id": key}))["evidence"]
                self.assertNotIn("title", item)
                self.assertEqual((item["id"], item["page"], item["offset"], item["text"]),
                                 (key, original["page"], original["offset"], original["text"]))
                self.assertFalse(original["title"])

    def begin_stage(self, **changes):
        access = _permissions(grant([self.key]) | changes, self.catalog)
        self.assertEqual(set(preview(self.roles, self.prompts, access, self.project)), {"Lead", "Analyst"})
        self.start(access)
        initial = body(MODEL, self.parent.messages, self.parent.definitions, policy=self.wires["Lead"])
        reserve_request(self.session, "Lead", uuid4().hex, initial)

    def step(self, name, args):
        self.seq = reserve_request(self.session, "Analyst", uuid4().hex, self.raw())
        return self.tool(name, args, self.seq)

    def gap_input(self, **changes):
        self.begin_stage(**changes)
        self.advance(self.step("search_knowledge", dict(query=self.query)))
        self.advance(self.step("read_evidence", dict(id=self.key)))
        return self.step("report_planning_gaps", dict(gaps=self.gaps))

    def complete(self, record, *, frame=None, guard=None):
        return runtime.finish_gap_report(self.roles, self.prompts, self.session, self.access,
                                         frame or self.frame, record, self.seq, guard or self.session.status)

    def test_stop_and_reopen(self):
        record = self.gap_input()
        self.complete(record)
        status = self.session.status()
        self.assertEqual(status, dict(terminal="gaps_reported", revision=1, attempts=4, versions={"project": 1}))
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.check_budget()
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.reserve("Lead", "another", fingerprint(5))
        self.session.close()
        before = self.db.path.read_bytes()
        journal = ReadOnlyJournal(self.db.path)
        receipt = journal.read_terminal("local")
        self.assertEqual(receipt["feedback"], dict(role="Analyst", status="no_publication",
                                                   published={}, gaps=self.gaps))
        self.assertEqual(receipt["steps"][-1]["gaps"], self.gaps)
        self.assertTrue(all(r["delivery"] == "not_sent" for r in receipt["steps"]))
        self.assertEqual(before, self.db.path.read_bytes())
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.db.begin("local", "retry", "resume", 1, {"project": self.project}, 10)
        with self.assertRaisesRegex(Denied, "not_published"):
            journal.read_brief(receipt["receipt_id"], None)

    def test_user_wait_is_neither_an_allowance_pause_nor_a_terminal(self):
        self.complete(self.gap_input(stop_after="wait_for_user"))
        self.assertEqual(self.session.status()["state"], "waiting_user")
        with self.assertRaisesRegex(Denied, "waiting_user"):
            self.session.check_budget()
        self.session.close()
        usage = self.db.usage("local")
        self.assertEqual(usage["state"], "waiting_user")
        self.assertEqual(usage["feedback"]["gaps"], self.gaps)
        self.assertEqual(usage["project_version"], 1)
        self.assertIsNone(usage["terminal"])
        self.assertNotIn("pause", usage)
        with self.assertRaisesRegex(Denied, "missing_terminal"):
            self.db.read_terminal("local")
        with self.assertRaisesRegex(Denied, "waiting_user"):
            self.db.begin("local", "next", "resume", 1, {"project": self.project}, 4)
        self.assertEqual(self.db.usage("local"), usage)

    def test_wait_preview_matches_the_actual_delegated_first_message(self):
        self.begin_stage(stop_after="wait_for_user")
        projected = preview(self.roles, self.prompts, self.access, self.project)
        for frame in (self.parent, self.frame):
            # The real child has its own UUID. Substitute only the preview's reproducible ID.
            context = decode(frame.messages[1]["content"])
            context["task"] = fingerprint([frame.role, self.project])[:32]
            messages = runtime.first_messages(self.prompts[frame.role], context)
            policy = policies(self.roles, self.prompts, self.access, self.project)[frame.role]
            raw = body(MODEL, messages, frame.definitions, policy=policy)
            self.assertIs(decode(raw).get("parallel_tool_calls"), False)
            self.assertEqual(projected[frame.role], {"bytes": len(raw), "sha256": sha256(raw).hexdigest()})

    def test_parallel_reply_still_stops_before_executing_any_tool(self):
        from test_core_resume import call
        self.begin_stage(stop_after="wait_for_user")
        calls = [call("read_commission"), call("search_knowledge", query=self.query)]
        message = dict(role="assistant", tool_calls=[dict(c, id=str(i)) for i, c in enumerate(calls)])
        response = {"choices": [dict(message=message, finish_reason="tool_calls")]}
        with self.assertRaisesRegex(Denied, "parallel_denied"):
            runtime.actions(response, self.frame.definitions, self.access, "Analyst", self.frame.task_id,
                            observe=lambda names: None)
        self.assertEqual(self.session.status()["versions"], {"project": 1})

    def test_wait_tools_follow_a_real_search_and_read(self):
        self.begin_stage(stop_after="wait_for_user")
        def offered():
            return {item["function"]["name"]: item["function"]["parameters"]
                    for item in decode(self.raw())["tools"]}
        self.assertEqual(set(offered()), {"read_commission", "search_knowledge"})
        self.advance(self.step("search_knowledge", dict(query="无匹配的工程测试")))
        self.assertNotIn("read_evidence", offered())
        self.advance(self.step("search_knowledge", dict(query=self.query)))
        self.assertEqual(offered()["read_evidence"]["properties"]["id"]["enum"], [self.key])
        self.assertNotIn("report_planning_gaps", offered())
        self.advance(self.step("read_evidence", dict(id=self.key)))
        self.assertIn("report_planning_gaps", offered())
        self.assertNotIn("read_evidence", offered())
        self.assertNotIn("search_knowledge", offered())
        self.complete(self.step("report_planning_gaps", dict(gaps=self.gaps)))
        self.assertEqual(self.db.usage("local")["state"], "waiting_user")

    def test_second_search_cannot_offer_an_already_read_hit(self):
        keys = [item["id"] for item in search("门诊 人次") if item["id"] != self.key]
        other = keys[0]
        self.begin_stage(stop_after="wait_for_user", evidence=[self.key, other])
        self.advance(self.step("search_knowledge", dict(query=self.query)))
        self.advance(self.step("read_evidence", dict(id=self.key)))
        self.advance(self.step("search_knowledge", dict(query="门诊 人次")))
        tools = {item["function"]["name"]: item["function"]["parameters"]
                 for item in decode(self.raw())["tools"]}
        self.assertEqual(tools["read_evidence"]["properties"]["id"]["enum"], [other])
        self.assertNotIn("search_knowledge", tools)
        self.assertIn("report_planning_gaps", tools)

    def test_mismatched_record_or_version_never_projects(self):
        row = read_many([self.key])[self.key]
        info = {k: row[k] for k in ("document", "version", "pages", "edition", "transcription")}
        seg = {k: row[k] for k in ("page", "title", "kind", "scope", "offset", "text")}
        self.assertEqual(evidence_id(info, seg), self.key)
        with self.assertRaisesRegex(Denied, "evidence_withdrawn"):
            read_many([evidence_id(info | {"version": "b"*64}, seg)])
        with self.assertRaisesRegex(Denied, "evidence_withdrawn"):
            read_many([evidence_id(info, seg | {"offset": row["offset"]+1})])
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            knowledge_projection("read_evidence", {"evidence": excerpt(row)}, ())
        for change in (dict(text=""), dict(text="伪造片段"), dict(page=1), dict(offset=-1),
                       dict(title="虚构标题"), dict(kind="table")):
            with self.subTest(change=change), self.assertRaises(Denied):
                knowledge_projection("read_evidence", {"evidence": excerpt(row) | change}, (self.key,))
        with self.assertRaises(Denied):
            knowledge_projection("search_knowledge", dict(status="found", hits=[locator(row) | {"page": 1}]),
                                 (self.key,))

    def test_no_title_does_not_allow_restricted_content(self):
        source = read_many([self.key])[self.key]
        doc = next(d for d in catalog() if d["version"] == source["version"])
        index = records(doc, ROOT)
        for key, row in index["records"].items():
            if row["title"] == "" and text_issue(excerpt(dict(id=key, **index["info"], **row))["text"]):
                restricted = excerpt(read_many([key])[key])
                with self.assertRaisesRegex(Denied, "disclosure_denied"):
                    knowledge_projection("read_evidence", dict(evidence=restricted), (key,))
                with self.assertRaisesRegex(Denied, "disclosure_denied"):
                    preview(self.roles, self.prompts, _permissions(grant([key]), self.catalog), self.project)
                return
        self.skipTest("no restricted untitled text in this edition")

    def test_expired_at_commit(self):
        record = self.gap_input(expires=1)
        with self.assertRaisesRegex(Denied, "expired"):
            self.complete(record)
        self.assertNotIn("terminal", self.session.status())
        self.assertNotIn("gaps", self.session.reads.finish("Analyst", self.frame.task_id))

    def test_forged_terminal_cannot_be_read(self):
        self.complete(self.gap_input())
        with self.db.transaction() as db:
            row = db.execute("SELECT summary FROM attempt_steps WHERE sequence=?", (self.seq,)).fetchone()
            summary = decode(row[0])
            summary["gaps"] = ["daily"]
            db.execute("UPDATE attempt_steps SET summary=? WHERE sequence=?", (encode(summary), self.seq))
        with self.assertRaisesRegex(Denied, "receipt_mismatch"):
            ReadOnlyJournal(self.db.path).read_terminal("local")

    def test_unread_report_does_not_stop_or_expose_gaps(self):
        self.begin_stage()
        record = self.step("report_planning_gaps", dict(gaps=self.gaps))
        with self.assertRaisesRegex(Denied, "evidence_unread"):
            self.complete(record)
        self.assertNotIn("terminal", self.session.status())
        self.assertNotIn("gaps", self.session.reads.finish("Analyst", self.frame.task_id))

    def test_new_debit_supersedes_previous_report(self):
        record = self.gap_input()
        self.session.reserve("Analyst", "newer", fingerprint("later"))
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.complete(record)
        self.assertNotIn("terminal", self.session.status())
        self.assertNotIn("gaps", self.session.reads.finish("Analyst", self.frame.task_id))

    def test_wrong_parent_task_version_grant_and_changed_receipt(self):
        record = self.gap_input()
        f = self.frame
        old = replace(f.turn, versions=f.turn.versions | {"project": 2})
        for changed in (replace(f, task_id=uuid4().hex), replace(f, parent_id=uuid4().hex),
                        replace(f, turn=old), replace(f, objective="other")):
            with self.assertRaisesRegex(Denied, "invalid_gap_receipt"):
                self.complete(record, frame=changed)
        forged = deepcopy(record)
        forged["result"]["output"]["gaps"] = ["journey"]
        with self.assertRaisesRegex(Denied, "invalid_gap_receipt"):
            self.complete(forged)
        def expired():
            raise Denied("expired")
        with self.assertRaisesRegex(Denied, "expired"):
            self.complete(record, guard=expired)
        original = self.access
        self.access = replace(original, evidence=())
        with self.assertRaisesRegex(Denied, "invalid_gap_receipt"):
            self.complete(record)
        self.assertNotIn("terminal", self.session.status())
        with self.assertRaisesRegex(Denied, "missing_terminal"):
            self.db.read_terminal("local")

    def test_seal_failure_rolls_back_entire_feedback(self):
        record = self.gap_input()
        with self.db.transaction() as db:
            db.execute("""CREATE TRIGGER reject_final BEFORE INSERT ON terminal_receipts
                        BEGIN SELECT RAISE(ABORT, 'stop test'); END""")
        with self.assertRaisesRegex(Denied, "already_recorded"):
            self.complete(record)
        with self.db.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM terminal_receipts").fetchone(), (0,))
            summary = decode(db.execute("SELECT summary FROM attempt_steps WHERE sequence=?",
                                        (self.seq,)).fetchone()[0])
            self.assertNotIn("gaps", summary)
            self.assertEqual(summary["outcome"], "read_only")
        self.assertNotIn("terminal", self.session.status())
        self.assertNotIn("gaps", self.session.reads.finish("Analyst", self.frame.task_id))

    def test_stopped_entry_never_reaches_provider_and_refuses_reentry(self):
        record = self.gap_input()
        self.complete(record)
        before = self.db.read_terminal("local")
        def forbidden(*args):
            self.fail("sealed job reached a new turn")
        runtime.collaborate(self.roles, self.prompts, self.project["commission"], self.session,
                            self.access, forbidden, forbidden)
        with self.assertRaises(Denied):
            self.complete(record)
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.reserve("Analyst", "next", fingerprint(1))
        self.assertEqual(self.db.read_terminal("local"), before)
