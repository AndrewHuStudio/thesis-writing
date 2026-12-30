"""Planning distinguishes measured inputs, arithmetic and hypothetical service conditions."""
from hashlib import sha256
import unittest

from agents.analyst import role
from core.contracts import Work
from core.data import Denied, encode
from shared.knowledge import ROOT, read_many, search
from shared.requirements import bind
from core.authority import wait_review
from core.store import Journal
from test_core_resume import ProtocolCase, call


def source(text):
    return dict(commission=text, source_sha256=sha256(text.encode()).hexdigest())


def plan(project, proposals=(), *, evidence=(), read=()):
    tool = next(item for item in role.tools if item.name == "plan_demand")
    version = 1 + len(project.get("supplements", []))
    work = Work(role.name, "unit", "核对条件", role.reads, role.writes, {"project": project},
                {"project": version}, tuple(evidence), frozenset(read))
    result = tool.run({"proposals": list(proposals)}, work)
    assert not result.publish
    if result.error:
        raise Denied(result.error)
    return result.output


class Planning(unittest.TestCase):
    def test_plan_is_a_registered_analyst_tool(self):
        self.assertIn("plan_demand", {t.name for t in role.tools})

    def test_peak_and_day_are_independent_lower_bounds_not_room_counts(self):
        p = source("内科日量80，首诊峰时10，其他峰时3，开诊8小时，每人次15分钟。")
        item, = plan(p)["departments"]
        self.assertEqual(item["facts"]["other_peak"], 3)
        self.assertEqual(item["derived"]["hourly_per_position"], 4)
        self.assertEqual(item["derived"]["positions"], {"daily": 3, "peak": 4, "required": 4})
        self.assertEqual(item["needs_user"], [])
        self.assertEqual(bind(p, 1)["unprovided"]["内科"], [])
        self.assertNotIn("rooms", item)

    def test_proposals_never_fill_factual_gaps_or_override_user_inputs(self):
        p = source("内科日量160，首诊峰时12，其他峰时0。")
        item, = plan(p, [dict(department="内科", hours=8, minutes=15)])["departments"]
        self.assertEqual(item["scenario"]["positions"]["required"], 5)
        self.assertEqual(set(item["confirm"]), {"hours", "service_rate"})
        self.assertNotIn("positions", item["derived"])
        self.assertNotIn("hours", item["facts"])
        replacement = p | dict(supplements=[dict(version=2, text="内科开诊6小时，每工位每小时5人次。")])
        current, = plan(replacement)["departments"]
        self.assertEqual(current["derived"]["positions"]["required"], 6)
        self.assertEqual(current["sources"]["hours"]["version"], 2)
        self.assertEqual(current["sources"]["daily"]["version"], 1)
        with self.assertRaisesRegex(Denied, "invalid_proposal"):
            plan(replacement, [dict(department="内科", hours=8)])

    def test_missing_peak_is_not_zero_and_beds_are_not_floor_visits(self):
        p = source("所属综合医院约800张住院床位。内科、外科门诊。内科首诊峰时6，每人次20分钟。")
        result = plan(p)
        for item in result["departments"]:
            self.assertIn("daily", item["needs_user"])
            self.assertIn("other_peak", item["needs_user"])
            self.assertNotIn("positions", item["derived"])
        self.assertIn("department_share", result["open_categories"])

    def test_conflicting_supplement_stops_arithmetic(self):
        p = source("内科日量80，首诊峰时10，其他峰时3，开诊8小时，每人次15分钟。")
        p["supplements"] = [dict(version=2, text="内科日量160。")]
        result = plan(p)
        self.assertIn("conflicting_evidence", result["open_categories"])
        self.assertNotIn("positions", result["departments"][0]["derived"])

    def test_local_conflict_keeps_independent_capacity_but_blocks_combined_share(self):
        p = source("内科日量80，首诊峰时10，其他峰时3，开诊8小时，每人次15分钟。外科日量60。")
        p["supplements"] = [dict(version=2, text="外科日量120。")]
        result = plan(p)
        rows = {item["department"]: item for item in result["departments"]}
        self.assertEqual(rows["内科"]["derived"]["positions"]["required"], 4)
        self.assertNotIn("share_of_listed_daily", rows["内科"]["derived"])
        self.assertEqual(rows["外科"]["derived"], {})
        self.assertEqual(rows["外科"]["conflicting_clauses"], [2])

    def test_missing_units_and_recommendations_do_not_supply_hard_facts(self):
        p = source("内科门诊。内科开诊8。建议内科每人次15分钟。")
        assessment = plan(p)
        self.assertIn("conflicting_evidence", assessment["open_categories"])
        self.assertEqual(assessment["departments"][0]["facts"], {})
        self.assertIn("service_rate", assessment["departments"][0]["needs_user"])

    @unittest.skipUnless((ROOT / "active.json").exists(), "private evidence not installed")
    def test_room_range_requires_an_actual_read_and_stays_advisory(self):
        key = next(h["id"] for h in search("分科门诊量诊室间数计算步骤") if h["kind"] == "table")
        p = source("内科日量180。")
        proposal = dict(department="内科", room_rate_evidence=key)
        with self.assertRaisesRegex(Denied, "evidence_unread"):
            plan(p, [proposal], evidence=[key])
        item, = plan(p, [proposal], evidence=[key], read=[key])["departments"]
        ref = item["scenario"]["room_reference"]
        self.assertEqual(ref["daily_rooms"], [3, 3])
        self.assertEqual(ref["page"], 111)
        self.assertEqual(ref["scope"], "commentary")
        self.assertIn("room_basis", item["confirm"])
        self.assertNotIn("rooms", item["derived"])
        self.assertNotIn(key.encode(), encode(item))

    def test_inconsistent_rate_is_a_conflict_not_a_design_choice(self):
        result = plan(source("内科日量80，首诊峰时10，其他峰时3，开诊8小时，每人次15分钟，每工位每小时5人次。"))
        self.assertIn("conflicting_evidence", result["open_categories"])
        self.assertEqual(result["departments"][0]["derived"], {})


@unittest.skipUnless((ROOT / "active.json").exists(), "private evidence not installed")
class PlanningTurns(ProtocolCase):
    def setUp(self):
        super().setUp()
        self.project = source("内科日量160，首诊峰时12，其他峰时0，开诊8小时，每人次15分钟。")
        self.goal = self.project["commission"]
        self.query = "分科门诊量诊室间数计算步骤"
        self.key = next(h["id"] for h in search(self.query) if h["kind"] == "table")
        _, self.grant = wait_review([self.key], self.catalog, planning=True)

    def prepare(self):
        with self.assertRaisesRegex(Denied, "limit_reached"):
            self.run_round(4, [self.delegate()], [call("search_knowledge", query=self.query)],
                           [call("read_evidence", id=self.key)],
                           [call("plan_demand", proposals=[dict(department="内科", room_rate_evidence=self.key)])])
        self.assertNotIn("plan_demand", self.inputs[1][2])
        self.assertIn("plan_demand", self.inputs[3][2])
        self.assertNotIn("report_planning_gaps", self.inputs[3][2])

    def test_resume_and_read_back_verifiable_advice_without_a_brief(self):
        self.prepare()
        journal = Journal(self.path)
        self.run_round(2, [call("report_planning_gaps", gaps=["room_basis", "journey"])])
        self.assertEqual(self.inputs[4][2], ["report_planning_gaps"])
        feedback = journal.usage("job")["feedback"]
        plan = feedback["planning"]
        self.assertEqual(plan["departments"][0]["derived"]["positions"]["required"], 5)
        self.assertEqual(plan["evidence"][0]["page"], 111)
        self.assertEqual(plan["evidence"][0]["id"], self.key)
        self.assertNotIn("text", plan["evidence"][0])
        self.assertEqual(feedback["published"], {})
        self.assertEqual(journal.usage("job")["state"], "waiting_user")
        with journal.transaction() as db:
            db.execute("UPDATE planning_feedback SET payload='{}' WHERE job='job'")
        with self.assertRaisesRegex(Denied, "receipt_mismatch"):
            journal.usage("job")

    def test_verified_daily_cannot_be_requested_again(self):
        self.prepare()
        with self.assertRaisesRegex(Denied, "invalid_arguments"):
            self.run_round(2, [call("report_planning_gaps", gaps=["daily"])])
        self.assertEqual(Journal(self.path).usage("job")["terminal"], "blocked")

    def test_unusable_proposal_can_be_corrected_without_changing_the_commission(self):
        self.run_round(7, [self.delegate()], [call("search_knowledge", query=self.query)],
                       [call("read_evidence", id=self.key)],
                       [call("plan_demand", proposals=[dict(department="内科", hours=7)])],
                       [call("plan_demand", proposals=[])],
                       [call("report_planning_gaps", gaps=["journey"])])
        self.assertEqual(self.inputs[4][1]["receipts"][0]["category"], "invalid_proposal")
        item = Journal(self.path).usage("job")["feedback"]["planning"]["departments"][0]
        self.assertEqual(item["facts"]["hours"], 8)
        self.assertNotIn("assumptions", item["scenario"])

    def test_empty_search_offers_real_catalog_terms_without_claiming_a_hit(self):
        from core.disclosure import policies
        from core.engine import use_tool
        from core.handoff import delegation_goals
        from core.host import MODEL
        from core.provider import body
        from core.runtime import delegate_frame, prepare_turn
        from core.data import decode
        session = Journal(self.path).begin("unit", "one", "run", 0, {"project": self.project}, 8)
        self.addCleanup(session.close)
        args = self.roles, self.prompts, session, self.grant
        lead = prepare_turn(*args, "Lead", self.goal, "a"*32)
        goal, = delegation_goals(self.roles["Lead"], self.grant.tools)["Analyst"]
        first = delegate_frame(*args, lead, dict(role="Analyst", goal=goal))
        result = use_tool(session, self.grant, self.roles["Analyst"], "search_knowledge",
                          {"query": "不命中示例"}, first.turn, first.task_id, goal, session.status)
        frame = prepare_turn(*args, "Analyst", goal, first.task_id,
                             [dict(name="search_knowledge", result=result)], parent_id=first.parent_id)
        wire = policies(self.roles, self.prompts, self.grant, self.project, reads=session.reads)["Analyst"]
        raw = body(MODEL, frame.messages, frame.definitions, policy=wire)
        packet = decode(raw)
        tools = {t["function"]["name"]: t["function"]["parameters"] for t in packet["tools"]}
        self.assertNotIn("read_evidence", tools)
        self.assertNotIn("plan_demand", tools)
        self.assertEqual(decode(packet["messages"][1]["content"])["receipts"][0]["status"], "no_match")
        row = read_many([self.key])[self.key]
        self.assertNotIn(row["text"].encode(), raw)
        self.assertNotIn(self.key.encode(), raw)
        suggestions = tools["search_knowledge"]["properties"]["query"]["enum"]
        self.assertIn(row["title"], suggestions)
        self.assertTrue(all(search(term, permitted=[self.key]) for term in suggestions))
