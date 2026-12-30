"""A current role may start work only with the inputs required for that objective."""
from dataclasses import replace

from core.authority import design_review
from core.disclosure import policies
from core.engine import catalog, turn_tools
from core.runtime import delegate_frame
from core.validation import InvalidArguments
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_tools_medigraph import semantics


class DelegationReadiness(NativeTurns):
    def setUp(self):
        self.start(specimen())
        self.access = replace(design_review(catalog(self.roles))[1], autonomous=True)
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)

    def offered(self):
        self.parent = self.current(self.parent)
        return self.visible(self.parent)[1]["delegate"]["properties"]["goal"]["enum"]

    def option(self, *tools):
        return next(d for d in self.roles["Lead"].delegations if d.tools == tools)

    def check_refused(self, *tools):
        option = self.option(*tools)
        self.assertNotIn(option.goal, self.offered())
        with self.assertRaises(InvalidArguments):
            delegate_frame(self.roles, self.prompts, self.session, self.access, self.parent,
                           dict(role=option.role, goal=option.goal))

    def step(self, frame, tool, args):
        self.assertIn(tool, self.visible(frame)[1])
        record = self.call(frame, tool, args)
        self.assertIsNone(record["result"]["error"])
        return self.current(frame, record)

    def test_project_alone_allows_planning_but_not_a_premature_handoff(self):
        self.assertCountEqual(self.offered(), [self.option("audit_program").goal,
                                              self.option("audit_program", "publish_brief").goal])
        for tools in [("journey_stations", "publish_brief"), ("predict_access",),
                      ("predict_access", "publish_topology"), ("read_predictions", "publish_topology"),
                      ("solve_layout",)]:
            with self.subTest(tools=tools):
                self.check_refused(*tools)
        self.assertEqual(self.session.status()["attempts"], 0)
        preview = turn_tools(self.roles["Lead"], self.access)
        schema = next(t["function"] for t in preview if t["function"]["name"] == "delegate")
        self.assertEqual(schema["parameters"]["properties"]["goal"]["enum"], self.offered())

    def test_compound_objectives_unlock_stages_and_repair_closes_old_inputs(self):
        self.offered()
        analyst = self.child("Analyst")
        self.assertFalse({"journey_stations", "publish_brief"} & self.visible(analyst)[1].keys())
        analyst = self.step(analyst, "audit_program", capacity(2))
        self.assertIn(self.option("journey_stations", "publish_brief").goal, self.offered())
        self.check_refused("predict_access")
        self.step(analyst, "publish_brief", trip("l", "r"))
        self.assertIn(self.option("predict_access", "publish_topology").goal, self.offered())
        self.check_refused("read_predictions", "publish_topology")
        self.check_refused("solve_layout")
        topo = self.child("Topology")
        topo = self.step(topo, "predict_access", dict(brief_version=1, method="Frequency", spaces=semantics()))
        self.assertIn(self.option("read_predictions", "publish_topology").goal, self.offered())
        self.check_refused("solve_layout")
        self.step(topo, "publish_topology", organization())
        self.assertIn(self.option("solve_layout").goal, self.offered())
        self.assertIn("solve_layout", self.visible(self.child("Layout"))[1])
        self.step(self.parent, "request_revision", dict(target="Topology", source="topology",
                  source_version=1, reason="复核开口", affected=["l", "r"]))
        self.check_refused("solve_layout")
        self.assertIn(self.option("read_predictions", "publish_topology").goal, self.offered())
        self.step(self.child("Topology"), "publish_topology", organization())
        self.assertIn(self.option("solve_layout").goal, self.offered())
        self.step(self.parent, "request_revision", dict(target="Analyst", source="brief",
                  source_version=1, reason="复核接诊", affected=["l"]))
        self.check_refused("predict_access")
        self.check_refused("solve_layout")

    def test_revision_options_require_visible_evidence(self):
        self.offered()
        self.assertNotIn("request_revision", self.visible(self.parent)[1])
        self.step(self.child("Analyst"), "audit_program", capacity(2))
        self.offered()
        options = self.visible(self.parent)[1]["request_revision"]["properties"]["source"]["enum"]
        self.assertEqual(options, ["draft"])
