"""Publication must retain the provenance and meaning of real-world table rows."""
import unittest

from agents.analyst import role
from app.launch import launch
from core.authority import design_review
from core.contracts import Work
from core.data import Denied
from core.disclosure import policies
from core.engine import catalog
from core.validation import validate_call
from test_agents_commission import NativeTurns
from test_agents_program import program
from test_commission_tables import USES
from test_source_view import survey


ZONES = """功能分区\t主要房间和设施\t使用要求
内科\t接诊、等候。\t避免交叉。
儿科\t等候。\t避免交叉。"""
VISITS = """项目\t暂定规模\t说明
日均就诊量\t首层约 100 人次\t其中内科复诊约 64 人次，儿科约 36 人次。"""
ROUTE = """功能分区\t主要房间和设施\t使用要求
公共\t门厅、等候、发药窗口。\t避免交叉。
诊疗\t全科诊室、采血位。\t避免交叉。
场景\t行程\t评审要点
门诊复诊\t由门厅经诊室至采血区，检查后返回诊区，取药离院。\t轮椅通行。"""


def operation(name, args, work):
    tool = next(t for t in role.tools if t.name == name)
    validate_call(tool.schema, args)
    return tool.run(args, work)


def prepare(commission, args):
    work = Work(role.name, "test", "test", role.reads, role.writes,
                {"project": {"commission": commission}}, {"project": 3})
    result = operation("audit_program", args, work)
    if result.error:
        raise AssertionError(result.output)
    work.data.update(result.publish)
    work.versions["draft"] = 1
    return work


def publish(work, *stops):
    trip = dict(id="visit", actor="patient", stops=list(stops or ("l", "r")))
    cases = work.data["draft"]["audit"]["spatial_program"].get("scenarios")
    if cases:
        trip["scenario_source"] = cases[0]["source"]
    return operation("publish_brief", dict(draft_version=1, journeys=[trip]), work)


def visits():
    args = program()
    args["basis"]["departments"][0]["department"] = "内科"
    args["rooms"][0]["department"] = "内科"
    return args


def route():
    args = program()
    diagnostic, waiting = args["rooms"]
    diagnostic["function"] = "全科诊室"
    for rid, name in [("h", "门厅"), ("b", "采血位"), ("p", "发药窗口")]:
        args["rooms"].append(dict(waiting, id=rid, name=name, function=name))
    return args


class TableCoverage(unittest.TestCase):
    def assert_issue(self, result, code):
        self.assertNotIn("brief", result.publish)
        self.assertIn(code, {row["code"] for row in result.output["issues"]})

    def test_one_waiting_room_cannot_silently_cover_two_zones(self):
        args = program()
        args["rooms"][1]["department"] = "内科"
        work = prepare(ZONES, args)
        self.assert_issue(publish(work), "function_zone_mismatch")
        plan = operation("plan_demand", {"proposals": []}, work).output
        self.assertEqual([(r["zone"], r["source"]) for r in plan["functions"] if r["name"] == "等候"],
                         [("内科", 1), ("儿科", 3)])
        args["rooms"][1]["group"] = "一组"
        args["rooms"].append(dict(args["rooms"][1], id="child", department="公共", group="儿科"))
        self.assertIn("brief", publish(prepare(ZONES, args)).publish)

    def test_explicit_sharing_identifies_the_use_and_zones(self):
        args = program()
        for text in ("等候区共享待核", "儿科与内科不共享等候区"):
            with self.subTest(text=text):
                args["assumptions"] = [text]
                self.assert_issue(publish(prepare(ZONES, args)), "function_zone_mismatch")
        args["assumptions"] = ["内科和儿科分时开诊，共用等候区，人流不重叠，容量待核。"]
        self.assertIn("brief", publish(prepare(ZONES, args)).publish)

    def test_missing_floor_and_department_volumes_are_not_hidden_by_generic_assumptions(self):
        args = visits()
        args["assumptions"] = ["各科均按试算，日量有差异，待核"]
        work = prepare(VISITS + "\n" + USES, args)
        self.assert_issue(publish(work), "demand_review_required")
        rows = operation("plan_demand", dict(proposals=[]), work).output["demand"]
        self.assertEqual([(r["name"], r["value"]) for r in rows if r["scope"] == "department"],
                         [("内科复诊", 64), ("儿科", 36)])
        args["assumptions"] = ["首层日量由100调整为64，因儿科分层接诊，待核。"]
        self.assert_issue(publish(prepare(VISITS + "\n" + USES, args)), "demand_review_required")
        args["assumptions"].append("儿科原日量36，本层暂按0，因分层接诊调整，待核。")
        self.assertIn("brief", publish(prepare(VISITS + "\n" + USES, args)).publish)

    def test_matching_floor_total_does_not_cover_a_missing_department_or_duplicate_service(self):
        args = visits()
        args["basis"].update(daily=100)
        args["basis"]["departments"][0]["daily"] = 100
        args["rooms"][0]["positions"] = 4
        args["basis"]["departments"].append(dict(args["basis"]["departments"][0],
                                                  department="儿科", daily=36, service=True))
        args["rooms"].append(dict(args["rooms"][0], id="s", department="儿科"))
        self.assert_issue(publish(prepare(VISITS + "\n" + USES, args)), "demand_review_required")
        args["basis"]["departments"][1].update(service=False, first_peak=0)
        args["basis"]["departments"][0]["daily"] = 64
        self.assertIn("brief", publish(prepare(VISITS + "\n" + USES, args)).publish)

    def test_narrative_revisit_and_collection_stops_must_occur_in_order(self):
        work = prepare(ROUTE, route())
        for path in [("h", "l"), ("h", "r", "b", "p"), ("h", "r", "l", "r", "p"),
                     ("h", "r", "b", "p", "r")]:
            with self.subTest(stops=path):
                self.assert_issue(publish(work, *path), "scenario_stops_mismatch")
        self.assertIn("brief", publish(work, "h", "r", "b", "r", "l", "p").publish)

    def test_an_unresolved_alternative_is_flagged_not_converted_to_a_required_chain(self):
        text = ROUTE.replace("由门厅经诊室至采血区，检查后返回诊区，取药离院", "由门厅至采血位或发药窗口")
        work = prepare(text, route())
        result = publish(work, "h", "p")
        scenario, = result.publish["brief"]["audit"]["spatial_program"]["scenarios"]
        self.assertTrue(scenario["review_required"])


class ReviewedChecklist(NativeTurns):
    def test_analyst_gets_the_missing_source_and_total_without_exposing_names_to_lead(self):
        project = survey(VISITS + "\n" + ZONES)
        digest = launch("check", {"project": project}, design=True)["scope_preview"]["project_view"]
        self.start(project)
        _, self.access = design_review(catalog(self.roles), project_view=digest)
        self.wires = policies(self.roles, self.prompts, self.access, project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        analyst = self.child("Analyst")
        args = visits() | {"project_version": 1}
        args["rooms"][1]["department"] = "内科"
        saved = self.call(analyst, "audit_program", args)
        analyst = self.current(analyst, saved)
        draft = self.visible(analyst)[0]["data"]["draft"]
        self.assertEqual(draft["unlisted_functions"], [
            dict(name="等候", quote="等候", zone="儿科", source=5)])
        self.assertEqual(draft["spatial_program"]["demand"][2]["name"], "儿科")
        result = self.call(analyst, "publish_brief", dict(
            draft_version=1, journeys=[dict(id="visit", actor="patient", stops=["l", "r"])]))
        receipt = self.visible(self.current(analyst, result))[0]["receipts"][0]
        self.assertEqual(set(receipt["issues"]), {"function_zone_mismatch", "demand_review_required"})
        lead = self.visible(self.current(self.parent))[0]["data"]["draft"]
        self.assertNotIn("unlisted_functions", lead)
        self.assertFalse(any("name" in r for r in lead["spatial_program"]["demand"]))

    def test_a_masked_zone_cannot_reappear_in_the_derived_checklist(self):
        source = survey("位于海山市新城区。\n" + ZONES.replace("儿科", "新城区"))
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            launch("check", {"project": source}, design=True)
