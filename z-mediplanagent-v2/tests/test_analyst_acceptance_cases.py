"""Deterministic inputs to native tools. All publications are isolated test records."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agents.analyst import role
from core.authority import Permissions
from core.data import decode, encode, fingerprint
from core.engine import use_tool
from core.store import Journal
from test_agents_batches import staged
from test_analyst_acceptance import Requirement, _coverage, check_delivery
from test_app_original import EXAMPLE, PROJECT, SOURCE
from test_core_outbound import specimen


COMMISSION = "接诊、等候。诊疗每日64，首诊峰时8，其他峰时0。患者从等候到接诊。"
NEEDS = (
    Requirement("接诊", "诊疗", "接诊", service=True, actor="patient"),
    Requirement("等候", "公共", "等候", actor="patient"),
    Requirement("诊疗每日64，首诊峰时8，其他峰时0", "诊疗", "接诊", daily=64, first_peak=8, other_peak=0),
)


class Acceptance(unittest.TestCase):
    def start(self, commission=COMMISSION, *, original=None):
        self.original = original or {"project": specimen() | {"commission": commission}}
        temp = TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="test_analyst_acceptance_")
        self.addCleanup(temp.cleanup)
        self.journal = Journal(Path(temp.name) / "unit.sqlite")
        self.session = self.journal.begin("unit", "local", "run", 0, self.original, 1)
        self.addCleanup(self.session.close)
        args, rooms = staged()
        self.args = args | {"rooms": rooms}
        self.trip = dict(draft_version=1, journeys=[dict(id="j", actor="patient", stops=["l", "r"])])

    def submit(self, name, args, key, version=1):
        view = self.session.snapshot(role.reads, role.writes)
        result = use_tool(self.session, Permissions({role.name: (name,)}, False), role,
                          name, args, view, "local", "离线算例", self.session.status)
        self.assertEqual(result["published"], {key: version}, result)
        return result["output"]

    def readback(self):
        status = self.session.status()
        self.assertEqual(status["attempts"], 0)
        with self.journal.transaction() as db:
            raw, = db.execute("SELECT documents FROM jobs WHERE job=?", (self.session.job,)).fetchone()
        return status["versions"], decode(raw)

    def publish(self):
        audit = self.submit("audit_program", self.args, "draft")["audit"]
        self.assertEqual(audit["issues"], [])
        self.submit("publish_brief", self.trip, "brief")
        return self.readback()

    def codes(self, report):
        return {item["code"] for item in report["issues"]}

    def rejected_proposal(self, requirements, error="unbalanced_program"):
        """Check the rejected proposal independently, without forging a published document."""
        audit = self.submit("audit_program", self.args, "draft")["audit"]
        self.assertEqual(audit["issues"], [])
        versions, docs = self.readback()
        turn = self.session.snapshot(role.reads, role.writes)
        result = use_tool(self.session, Permissions({role.name: ("publish_brief",)}, False),
                          role, "publish_brief", self.trip, turn, "local", "离线核验", self.session.status)
        self.assertEqual((result["error"], result["published"]), (error, {}))
        self.assertEqual(self.readback(), (versions, docs))
        checked = check_delivery(self.original, versions, docs)
        self.assertEqual(checked["issues"], [dict(code="missing_document", key="brief")])
        self.assertEqual(checked["audit"]["issues"], [])
        report = dict(issues=[], manual=[], audit=checked["audit"])
        _coverage(report, requirements, self.original["project"], docs["draft"][1], self.trip["journeys"])
        return report

    def test_original_identity_without_a_delivery_is_insufficient(self):
        raw = EXAMPLE.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), SOURCE)
        original = decode(raw)
        self.assertEqual(fingerprint(original), PROJECT)
        self.start(original=original)
        report = check_delivery(original, *self.readback())
        self.assertEqual(report["issues"], [dict(code="missing_document", key=key)
                                           for key in ("draft", "brief")])
        self.assertNotIn("audit", report)

    def test_balanced_delivery_still_needs_evidence_and_route_review(self):
        self.start()
        versions, docs = self.publish()
        before = encode(docs)
        report = check_delivery(self.original, versions, docs, NEEDS)
        self.assertEqual(report["issues"], [])
        pool, = report["audit"]["departments"]
        self.assertEqual((pool["daily"], pool["daily_capacity"]), (64, 64))
        self.assertEqual((pool["peak_load"], pool["hourly_capacity"], pool["room_ids"]), (8, 8, ["r"]))
        checks = {item["code"]: item for item in report["manual"]}
        self.assertFalse(checks["verify_evidence"]["quoted"])
        self.assertEqual(checks["verify_assumptions"]["assumptions"], self.args["assumptions"])
        self.assertEqual(checks["verify_indoor_routes"]["unrepresented"], ["service"])
        self.assertEqual(encode(docs), before)
        self.assertEqual(self.readback(), (versions, docs))

    def test_added_non_service_use_missing_from_both_scope_and_rooms(self):
        self.start(COMMISSION + "另设储藏。")
        need = Requirement("储藏", "辅助", "储藏")
        report = self.rejected_proposal((*NEEDS, need))
        self.assertEqual(self.codes(report), {"scope_shortfall", "room_shortfall"})
        self.assertEqual({issue["quote"] for issue in report["issues"]}, {"储藏"})
        self.assertEqual(report["audit"]["issues"], [])
        unreviewed = check_delivery(self.original, *self.readback())
        pending = next(item for item in unreviewed["manual"] if item["code"] == "unmapped_commission")
        self.assertIn("另设储藏", pending["fragments"])

    def test_complete_submission_without_scope_cannot_hide_a_missing_service(self):
        self.start(COMMISSION + "另设乙组复查。")
        del self.args["basis"]["scope"]
        self.args["assumptions"].append("乙组复查")
        needs = (*NEEDS, Requirement("乙组复查", "乙组", "复查", service=True))
        report = self.rejected_proposal(needs)
        self.assertEqual(self.codes(report), {"missing_pool", "room_shortfall"})
        self.assertIn("implicit_scope", {item["code"] for item in report["manual"]})

    def test_revised_demand_can_be_balanced_against_the_wrong_targets(self):
        text = COMMISSION.replace("每日64，首诊峰时8，其他峰时0", "每日72，首诊峰时9，其他峰时1")
        self.start(text)
        changed = Requirement("诊疗每日72，首诊峰时9，其他峰时1", "诊疗", "接诊",
                              daily=72, first_peak=9, other_peak=1)
        report = self.rejected_proposal((*NEEDS[:2], changed))
        self.assertEqual({(i["field"], i["expected"], i["actual"]) for i in report["issues"]},
                         {("daily", 72, 64), ("first_peak", 9, 8), ("other_peak", 1, 0)})
        versions, docs = self.readback()
        stale = check_delivery(self.original, versions, docs, NEEDS)
        self.assertEqual(self.codes(stale), {"requirement_not_in_original", "missing_document"})
        old = {"project": self.original["project"] | {"commission": COMMISSION}}
        self.assertEqual(self.codes(check_delivery(old, versions, docs, NEEDS)), {"wrong_project", "missing_document"})

    def test_changed_function_is_checked_against_new_commission(self):
        self.start(COMMISSION.replace("等候", "登记"))
        self.args["basis"]["scope"][1].update(source="登记", function="登记")
        self.args["rooms"][1].update(name="登记", function="登记")
        needs = (NEEDS[0], Requirement("登记", "公共", "登记", actor="patient"), NEEDS[2])
        versions, docs = self.publish()
        self.assertEqual(check_delivery(self.original, versions, docs, needs)["issues"], [])
        self.assertEqual(self.codes(check_delivery(self.original, versions, docs, NEEDS)),
                         {"requirement_not_in_original"})

    def test_department_shares_swapped_under_identical_totals(self):
        self.start("接诊、等候、复查。诊疗日量48首诊6。复查日量16首诊2。")
        basis = self.args["basis"]
        basis.update(daily=64, first_peak=8)
        first = basis["departments"][0]
        del first["daily"]
        first.update(daily_share=.25, first_peak=2)
        basis["departments"].append(dict(department="复查", source="复查", first_peak=6,
                                         daily_share=.75, other_peak=1, hourly_per_position=4, hours=8))
        basis["scope"].append(dict(department="复查", function="复查", count=1, source="复查"))
        self.args["rooms"].append(self.args["rooms"][0] | dict(id="x", name="复查室",
                                                              department="复查", function="复查"))
        needs = (Requirement("诊疗日量48首诊6", "诊疗", "接诊", daily=48, first_peak=6),
                 Requirement("复查日量16首诊2", "复查", "复查", daily=16, first_peak=2))
        report = self.rejected_proposal(needs)
        audit = report["audit"]
        self.assertEqual((audit["daily"], audit["first_peak"]), (64, 8))
        self.assertEqual((audit["departments"][1]["peak_load"],
                          audit["departments"][1]["hourly_capacity"]), (7, 8))
        self.assertEqual({(i["department"], i["field"], i["actual"]) for i in report["issues"]},
                         {("诊疗", "daily", 16), ("诊疗", "first_peak", 2),
                          ("复查", "daily", 48), ("复查", "first_peak", 6)})

    def test_balanced_draft_without_brief_can_only_be_checked_for_program_gaps(self):
        self.start(COMMISSION + "等候至少两室。")
        self.submit("audit_program", self.args, "draft")
        need = Requirement("等候至少两室", "公共", "等候", minimum_rooms=2, actor="patient")
        report = check_delivery(self.original, *self.readback(), (need,))
        self.assertEqual(self.codes(report), {"missing_document", "scope_shortfall", "room_shortfall"})
        self.assertNotIn("verify_indoor_routes", {item["code"] for item in report["manual"]})

    def test_unrelated_quote_and_empty_assumptions_are_not_evidence_of_rates(self):
        self.start()
        basis = self.args["basis"]
        basis["source"] = basis["departments"][0]["source"] = "接诊"
        basis["scope"][1]["source"] = "接诊"
        self.args["assumptions"] = []
        report = self.rejected_proposal(NEEDS)
        self.assertEqual(report["issues"], [])
        self.assertTrue({"no_assumptions", "check_scope_quote", "verify_evidence"} <=
                        {item["code"] for item in report["manual"]})

    def test_permitted_stops_do_not_imply_requested_visit(self):
        self.start()
        self.args["rooms"][1]["access"].append("staff")
        self.trip["journeys"][0]["actor"] = "staff"
        report = self.rejected_proposal(NEEDS, "invalid_journey")
        self.assertEqual(self.codes(report), {"missing_visit"})
        self.assertEqual({i["actor"] for i in report["issues"]}, {"patient"})

    def test_partial_scope_and_revised_draft_do_not_certify_old_brief(self):
        self.start()
        rooms = self.args.pop("rooms")
        self.submit("audit_program", self.args, "draft")
        partial = check_delivery(self.original, *self.readback(), NEEDS)
        self.assertTrue({"missing_document", "total_mismatch", "hourly_shortage", "daily_shortage"}
                        <= self.codes(partial))
        self.submit("audit_program", dict(project_version=1, draft_version=1, rooms=rooms), "draft", 2)
        self.submit("publish_brief", self.trip | {"draft_version": 2}, "brief")
        versions, docs = self.readback()
        self.assertEqual(check_delivery(self.original, versions, docs, NEEDS)["issues"], [])
        edit = dict(project_version=1, draft_version=2, replace_ids=["r"],
                    rooms=[rooms[0] | {"max_area": 24}])
        self.submit("audit_program", edit, "draft", 3)
        self.assertEqual(self.codes(check_delivery(self.original, *self.readback(), NEEDS)),
                         {"stale_dependency"})
        stale = check_delivery(self.original, versions | {"brief": 2}, docs, NEEDS)
        self.assertEqual(self.codes(stale), {"stale_version"})

    def test_recompute_on_copies_detects_divergence_and_invalid_stops(self):
        self.start()
        versions, docs = self.publish()
        for code, key, path, value in (
            ("draft_mismatch", "draft", ("audit", "daily"), 1),
            ("brief_mismatch", "brief", ("rooms", 0, "positions"), 7),
            ("unavailable_station", "brief", ("journeys", 0, "stops", 1), "absent"),
            ("stale_version", "draft", ("project_version",), 2),
            ("stale_version", "brief", ("draft_version",), 2),
            ("invalid_arguments", "draft", ("basis", "departments", 0, "hours"), -2),
            ("hourly_shortage", "draft", ("rooms", 0, "positions"), 1),
            ("missing_evidence", "draft", ("basis", "scope", 0, "source"), "无此原文"),
        ):
            with self.subTest(path=path):
                altered = deepcopy(docs)
                target = altered[key][1]
                for field in path[:-1]:
                    target = target[field]
                target[path[-1]] = value
                self.assertIn(code, self.codes(check_delivery(self.original, versions, altered, NEEDS)))
        self.assertEqual(self.readback(), (versions, docs))
