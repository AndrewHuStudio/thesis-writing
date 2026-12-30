"""Offline, explicit protocol examples with real store, projections and role tools."""
from dataclasses import replace
from hashlib import sha256
from time import time
from types import SimpleNamespace

from app.launch import launch
from core.authority import Permissions, _permissions, validate
from core.data import Denied, decode, fingerprint
from core.store import Journal
from test_core_resume import ProtocolCase, call
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_agents_integration import organization
from test_tools_medigraph import semantics
from test_gap_stop import grant
from shared.knowledge import ROOT, search


class Supplements(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.original = {"project": self.project}
        self.additions = [dict(version=2, text="内科日量64。")]

    def test_check_binds_supplement_without_replacing_source(self):
        result = launch("check", self.original | dict(supplements=self.additions))
        self.assertEqual(result["project"], fingerprint(self.original))
        self.assertEqual(result["source_sha256"], self.project["source_sha256"])
        self.assertEqual(result["supplements"], fingerprint(self.additions))
        self.assertEqual(result["contract"]["version"], 2)
        self.assertNotIn("daily", result["contract"]["unprovided"]["内科"])
        self.assertIn("daily", result["contract"]["unprovided"]["外科"])
        self.assertEqual(set(result["outbound"]), set(self.roles))

    def test_scope_binds_full_history_and_forbids_run(self):
        host = SimpleNamespace(subject="local", endpoint="unit", model="unit")
        project = fingerprint(self.original)
        scope = dict(job="job", decision="decision", action="resume", revision=1, project=project,
                     build="build", subject="local", endpoint="unit", model="unit", parallel=False,
                     tools={"Lead": ["delegate"], "Analyst": ["read_commission"]}, limit=5,
                     disclosure="role_context_and_tools", expires=int(time()) + 60)
        signed = scope | {"supplements": fingerprint(self.additions)}
        def check(data, items):
            return validate(host, data, data["action"], project, "build", self.catalog, supplements=items)
        self.assertEqual(check(signed, self.additions).supplements, fingerprint(self.additions))
        for data, items in ((scope, self.additions), (signed, None),
                            (signed, [dict(version=2, text="内科日量99。")]),
                            (signed | dict(action="run", revision=0), self.additions)):
            with self.subTest(data=data["action"]), self.assertRaises(Denied):
                check(data, items)

    def test_invalid_and_repeated_additions(self):
        for bad in ([], {}, [dict(version=True, text="数据")], [dict(version=3, text="数据")],
                    [dict(version=2, text="  ")], [dict(version=2, text="数据", job="job")],
                    self.additions + [dict(version=3, text="内科日量64。")]):
            with self.subTest(bad=bad), self.assertRaisesRegex(Denied, "invalid_supplements"):
                launch("check", self.original | {"supplements": bad})
        result = launch("check", self.original | {"supplements": [dict(version=2, text="联系人姓名")]})
        self.assertEqual(result["outbound"], {"reason": "disclosure_denied"})

    def test_update_cannot_change_a_pending_assignment_or_reuse_its_decision(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()])
        journal = Journal(self.path)
        access = replace(self.grant, supplements=fingerprint(self.additions))
        with self.assertRaisesRegex(Denied, "wrong_supplements"):
            journal.begin("job", "retry", "resume", 1, self.original, 2,
                          supplements=self.additions, permissions=access)
        with self.assertRaisesRegex(Denied, "already_recorded"):
            journal.begin("job", "round1", "resume", 1, self.original, 1)
        self.assertEqual(journal.usage("job")["state"], "paused")
        self.run_round(2, [], [])
        self.assertEqual(self.inputs[1][0], "Analyst")

    def test_wrong_project_revision_or_failed_admission_cannot_consume_wait(self):
        journal = self.wait()
        before = journal.usage("job")
        access = replace(self.grant, supplements=fingerprint(self.additions))
        def stopped():
            raise Denied("stopped")
        for change in (dict(revision=2), dict(job="different"), dict(build="changed"),
                       dict(initial={"project": self.project | {"commission": "替换"}}), dict(guard=stopped)):
            args = dict(job="job", decision="retry", action="resume", revision=1, initial=self.original,
                        limit=2, supplements=self.additions, permissions=access)
            with self.subTest(change=change), self.assertRaises(Denied):
                journal.begin(**(args | change))
            self.assertEqual(journal.usage("job"), before)

    def test_matching_hard_data_survives_and_conflicting_update_is_not_an_override(self):
        update = self.additions + [dict(version=3, text="内科日量88。")]
        contract = launch("check", self.original | dict(supplements=update))["contract"]
        self.assertEqual(contract["unresolved"], [2])
        self.assertEqual(contract["source_versions"], [1, 2, 3])
        self.assertEqual(contract["hard"][-1]["targets"]["daily"], 64)

    def wait(self, *, supplements=None):
        if not (ROOT / "active.json").is_file():
            self.skipTest("local knowledge not installed")
        query = "编制床位数与日门诊量"
        key = search(query)[0]["id"]
        scope = grant([key]) | dict(stop_after="wait_for_user", expires=int(time()) + 90)
        if supplements:
            scope["supplements"] = fingerprint(supplements)
        self.grant = _permissions(scope, self.catalog)
        self.run_round(5, [self.delegate()], [call("search_knowledge", query=query)],
                       [call("read_evidence", id=key)], [call("report_planning_gaps", gaps=["daily"])],
                       supplements=supplements)
        journal = Journal(self.path)
        self.assertEqual(journal.usage("job")["state"], "waiting_user")
        return journal

    def test_new_grant_restarts_lead_and_preserves_budget_across_second_wait(self):
        journal = self.wait()
        self.wait(supplements=self.additions)
        self.assertEqual(self.inputs[4][0], "Lead")
        current = self.inputs[4][1]
        self.assertNotEqual(current["task"], self.inputs[0][1]["task"])
        self.assertNotIn("receipts", current)
        self.assertEqual(current["goal"], self.goal)
        self.assertEqual(current["data"]["project"], self.project | dict(supplements=self.additions))
        self.assertEqual(self.inputs[5][1]["versions"]["project"], 2)
        self.assertEqual(journal.usage("job")["attempts"], 8)
        for items in (self.additions, [dict(version=2, text="改写"), dict(version=3, text="新资料")]):
            self.grant = replace(self.grant, supplements=fingerprint(items))
            with self.assertRaises(Denied):
                self.run_round(1, [], supplements=items)
        self.assertEqual(journal.usage("job")["attempts"], 8)
        self.assertEqual(journal.usage("job")["state"], "waiting_user")

    def test_rejected_update_keeps_wait_and_allows_corrected_retry(self):
        journal = self.wait()
        before = journal.usage("job")
        valid = replace(self.grant, supplements=fingerprint(self.additions))
        for permissions in (self.grant, replace(valid, expires=1), replace(valid, supplements="a"*64)):
            with self.assertRaises(Denied):
                journal.begin("job", "retry", "resume", 1, self.original, 1,
                              supplements=self.additions, permissions=permissions)
            self.assertEqual(journal.usage("job"), before)
        self.grant = valid
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(1, [self.delegate()], supplements=self.additions)
        self.assertEqual(journal.usage("job")["state"], "paused")
        self.assertEqual(journal.usage("job")["supplements"], fingerprint(self.additions))
        with self.assertRaises(Denied):
            self.run_round(2, [], [])
        self.run_round(2, [], [], supplements=self.additions)
        self.assertEqual([r[0] for r in self.inputs[4:]], ["Lead", "Analyst", "Lead"])
        self.assertEqual(journal.usage("job")["attempts"], 7)

    def test_original_bytes_survive_supplement_even_with_windows_line_endings(self):
        self.goal = "内科、外科门诊。\r\n"
        self.project = dict(commission=self.goal, source_sha256=sha256(self.goal.encode()).hexdigest())
        journal = self.wait()
        self.wait(supplements=self.additions)
        self.assertEqual(self.inputs[4][1]["goal"], self.goal.replace("\r\n", "\n"))
        with journal.transaction() as db:
            raw, = db.execute("SELECT documents FROM jobs WHERE job='job'").fetchone()
        saved = decode(raw)["project"][1]
        self.assertEqual(saved["commission"].encode(), self.goal.encode())
        self.assertEqual(saved["source_sha256"], self.project["source_sha256"])

    def test_modified_wait_proof_is_not_resumable(self):
        journal = self.wait()
        with journal.transaction() as db:
            db.execute("UPDATE user_waits SET digest='wrong' WHERE job='job'")
        with self.assertRaisesRegex(Denied, "receipt_mismatch"):
            journal.usage("job")
        self.grant = replace(self.grant, supplements=fingerprint(self.additions))
        with self.assertRaisesRegex(Denied, "receipt_mismatch"):
            self.run_round(3, [], supplements=self.additions)
        self.assertEqual(len(self.inputs), 4)

    def test_updated_input_hides_complete_downstream_chain_and_requires_republication(self):
        self.project = specimen()
        self.goal = self.project["commission"]
        self.grant = Permissions(self.catalog, False)
        prediction = dict(brief_version=1, method="Frequency", spaces=semantics())
        layout = dict(brief_version=1, topology_version=1, rationale="检查版本")
        self.run_round(12, [self.delegate()], [call("audit_program", **capacity(2))],
                       [call("publish_brief", **trip("l", "r"))], [self.delegate("Topology")],
                       [call("predict_access", **prediction)], [call("publish_topology", **organization())],
                       [self.delegate("Layout")], [call("solve_layout", **layout)], [])
        self.assertIn("layout", self.inputs[-1][1]["data"])
        journal = self.wait()
        self.assertEqual(self.revision, 6)
        additions = [dict(version=2, text="患者从等候到接诊。")]
        self.grant = Permissions({"Lead": ("delegate",), "Analyst": ("audit_program", "publish_brief")},
                                 False, stop_after="brief", supplements=fingerprint(additions))
        self.run_round(5, [self.delegate()], [call("audit_program", **(capacity(2) | {"project_version": 2}))],
                       [call("publish_brief", **(trip("r", "l") | {"draft_version": 2}))],
                       [call("publish_brief", **(trip("l", "r") | {"draft_version": 2}))],
                       supplements=additions)
        self.assertEqual(self.inputs[-1][1]["receipts"][0]["category"], "invalid_journey")
        lead = self.inputs[-4][1]
        self.assertEqual(lead["data"], {"project": self.project | dict(supplements=additions)})
        for key in ("draft", "brief", "predictions", "topology", "layout"):
            self.assertEqual(lead["versions"][key], 1)
        receipt = journal.read_terminal("job")
        self.assertEqual(receipt["terminal"], "brief_ready")
        fresh = journal.read_brief(receipt["receipt_id"], None)
        self.assertEqual(fresh["versions"]["brief"], 2)
        self.assertEqual(fresh["brief"]["project_version"], 2)
        self.assertEqual(fresh["brief"]["audit"]["requirements"]["version"], 2)
        self.assertEqual(journal.usage("job")["state"], "sealed")
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.run_round(2, [], supplements=additions)
