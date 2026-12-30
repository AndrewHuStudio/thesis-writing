"""Exercise the native handoff and readback for a reviewed table, without a model service."""
from app.launch import launch
from core.authority import design_review
from core.disclosure import policies
from core.engine import catalog
from shared.medigraph import REPOSITORY, RUN_HASH
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_commission_tables import SCENES, USES
from test_core_feedback import capacity, trip
from test_source_view import survey
from test_tools_medigraph import semantics


SCALE = """项目\t暂定规模\t设计说明
日均就诊量\t门诊部约 64 人次
首层约 64 人次\t其中诊疗约 64 人次。"""


class SourceHandoffs(NativeTurns):
    def setUp(self):
        project = survey("\n".join((SCALE, USES, SCENES)))
        project["layout_site"]["entrances"] = [
            dict(id="south", role="patient", point=[13, 0]), dict(id="north", role="service", point=[13, 21])]
        review = launch("check", {"project": project}, design=True)
        self.assertFalse(review["authorized"])
        self.start(project)
        _, self.access = design_review(catalog(self.roles), project_view=review["scope_preview"]["project_view"])
        self.wires = policies(self.roles, self.prompts, self.access, project, reads=self.session.reads)
        self.parent = self.current(self.parent)

    def act(self, frame, name, **args):
        self.assertIn(name, self.visible(frame)[1])
        record = self.call(frame, name, args)
        if name == "predict_access" and record["result"]["error"] == "model_unavailable":
            self.skipTest("frozen MediGraph environment not installed")
        self.assertIsNone(record["result"]["error"], record)
        return record

    def handoff(self, frame, published):
        result = self.session.reads.finish(frame.role, frame.task_id)
        self.parent = self.current(self.parent, dict(name="delegate", result=result))
        lead = self.visible(self.parent)[0]
        self.assertEqual(lead["receipts"][0]["published"], published)
        return lead["data"]

    def plan(self):
        analyst = self.child("Analyst")
        plan = self.act(analyst, "plan_demand", proposals=[])
        analyst = self.current(analyst, plan)
        planning = self.visible(analyst)[0]["receipts"][0]["planning"]
        self.assertEqual([(r["scope"], r["value"]) for r in planning["demand"]],
                         [("outpatient", 64), ("single_storey", 64), ("department", 64)])
        scenario, = planning["scenarios"]
        self.assertEqual(scenario["actors"], ["patient"])
        draft = self.act(analyst, "audit_program", **capacity(2))
        analyst = self.current(analyst, draft)
        journey = trip("l", "r")
        journey["journeys"][0]["scenario_source"] = scenario["source"]
        self.act(analyst, "publish_brief", **journey)
        brief = self.handoff(analyst, {"draft": 1, "brief": 1})["brief"]
        self.assertEqual(brief["journeys"], journey["journeys"])
        return brief

    def test_table_reaches_topology_without_sending_the_private_audit(self):
        brief = self.plan()
        context, tools = self.visible(self.child("Topology"))
        self.assertEqual(context["data"]["brief"], brief)
        self.assertNotIn("audit", brief)
        self.assertIn("predict_access", tools)
        self.assertNotIn("publish_topology", tools)
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_frozen_prediction_layout_and_lead_readback_retain_the_scenario(self):
        run = REPOSITORY / "m-MediGraph/experiments/phase09-independent/frozen/20261207/run.json"
        if not run.is_file():
            self.skipTest("frozen MediGraph research data not installed")
        brief = self.plan()
        topo = self.child("Topology")
        predicted = self.act(topo, "predict_access", brief_version=1, spaces=semantics())
        topo = self.current(topo, predicted)
        model = self.visible(topo)[0]["data"]["predictions"]
        self.assertEqual((model["method"], model["score_meaning"]), ("MLP", "ranking_logit"))
        self.assertEqual(topo.turn.data["predictions"]["run_sha256"], RUN_HASH)
        self.act(topo, "publish_topology", **organization())
        self.handoff(topo, {"predictions": 1, "topology": 1})
        layout = self.child("Layout")
        self.assertEqual(self.visible(layout)[0]["data"]["brief"], brief)
        self.act(layout, "solve_layout", brief_version=1, topology_version=1, rationale="核对候诊至接诊路径")
        summary = self.handoff(layout, {"layout": 1})["layout"]
        self.assertEqual(summary["status"], "feasible")
        candidate = summary["candidates"][0]
        path = self.session.snapshot(("layout",), ()).data["layout"]["measurements"]["journey_paths"]
        self.assertEqual(path["visit"], ["l", "r"])
        choice = dict(layout_version=1, candidate_id=candidate["candidate_id"])
        review = self.act(self.parent, "inspect_candidate", **choice)
        self.parent = self.current(self.parent, review)
        evidence = self.visible(self.parent)[0]["receipts"][0]["summary"]
        self.assertEqual(evidence, candidate | {"layout_version": 1})
        self.act(self.parent, "select_candidate", **choice, pending=evidence["pending"], reason="保留专业待审项")
        terminal = self.db.read_terminal("local")
        self.assertEqual((terminal["terminal"], terminal["attempts"]), ("selected", 0))
        selected = self.db.read_selection(terminal["receipt_id"], None)
        self.assertEqual(selected["candidate"]["id"], choice["candidate_id"])
        self.assertEqual(selected["brief"]["journeys"], brief["journeys"])
        self.assertEqual(selected["topology"]["method"], "MLP")
        self.assertFalse(selected["selection"]["completed"])

    def test_analyst_can_declare_the_scope_by_batch_without_silently_omitting_other_uses(self):
        analyst = self.child("Analyst")
        plan = self.act(analyst, "plan_demand", proposals=[])
        analyst = self.current(analyst, plan)
        planning = self.visible(analyst)[0]["receipts"][0]["planning"]
        first, second = planning["functions"]
        batch = capacity(2)
        waiting = batch["rooms"].pop()
        batch["basis"]["scope"] = [dict(department="诊疗", function=first["name"],
                                        count=1, source=first["quote"])]
        draft = self.act(analyst, "audit_program", **batch)
        analyst = self.current(analyst, draft)
        pending = self.visible(analyst)[0]["data"]["draft"]["unlisted_functions"]
        self.assertEqual(pending, [second])
        self.assertNotIn("unlisted_functions", self.visible(self.current(self.parent))[0]["data"]["draft"])
        self.assertNotIn("brief", self.session.status()["versions"])
        next_scope = [dict(department="公共", function=second["name"], count=1, source=second["quote"])]
        extra = self.act(analyst, "audit_program", project_version=1, draft_version=1,
                         basis=batch["basis"] | {"scope": next_scope}, rooms=[waiting])
        analyst = self.current(analyst, extra)
        draft = self.visible(analyst)[0]["data"]["draft"]
        self.assertEqual(draft["unlisted_functions"], [])
        self.assertEqual(len(draft["basis"]["scope"]), 2)
        response = trip("l", "r")
        response["journeys"][0]["scenario_source"] = planning["scenarios"][0]["source"]
        self.act(analyst, "publish_brief", **dict(response, draft_version=2))
        data = self.handoff(analyst, {"draft": 2, "brief": 1})
        self.assertEqual(len(data["brief"]["rooms"]), 2)
