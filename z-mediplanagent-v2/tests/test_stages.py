"""Real tool transactions only. Never construct a model reply."""
from dataclasses import replace
import unittest

from app.launch import assemble
from core.authority import _permissions, design_review
from core.data import Denied
from core.disclosure import policies
from test_agents_commission import NativeTurns
from test_agents_integration import organization, seed_legacy_topology
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_tools_medigraph import semantics


class RestrictedStages(unittest.TestCase):
    def test_permissions_cannot_imply_evidence_or_new_downstream_roles(self):
        _, catalog, _ = assemble()
        grant = dict(disclosure="role_context_and_tools", parallel=False, stop_after="brief",
                     tools={"Lead": ["delegate"], "Analyst": ["audit_program", "publish_brief"]})
        self.assertEqual(_permissions(grant, catalog).stop_after, "brief")
        for bad in (dict(repair=True), dict(parallel=True), dict(evidence=["invalid"]),
                    dict(tools=grant["tools"] | {"Topology": []}),
                    dict(tools=grant["tools"] | {"Analyst": ["read_evidence", "publish_brief"]})):
            with self.subTest(change=bad), self.assertRaises(Denied):
                _permissions(grant | bad, catalog)


class Stages(NativeTurns):
    def test_gap_handoff_is_bound_to_analyst_and_grant(self):
        self.start(specimen())
        self.access = replace(self.access, tools=self.access.tools | {
            "Analyst": (*self.access.tools["Analyst"], "report_planning_gaps")})
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        child = self.child("Analyst")
        gaps = ["first_peak", "service_rate"]
        self.act(child, "report_planning_gaps", {"gaps": gaps})
        ref = self.session.reads.finish(child.role, child.task_id)
        self.assertEqual(ref["gaps"], gaps)
        def receipt(value):
            frame = self.current(self.parent, dict(name="delegate", result=value))
            return self.visible(frame)[0]["receipts"][0]
        self.assertEqual(receipt(ref)["status"], "no_publication")
        self.assertEqual(receipt(ref)["gaps"], gaps)
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            receipt(ref | dict(gaps=["daily"]))
        self.assertEqual(self.session.status()["versions"], {"project": 1})

    def test_usage_is_read_only_and_does_not_refund_debits(self):
        self.start(specimen())
        self.session.reserve("Lead", "reserve-one", "only-a-digest")
        self.session.reserve("Analyst", "reserve-two", "only-a-digest")
        before = self.db.path.read_bytes()
        usage = self.db.usage("local")
        self.assertEqual(usage["by_role"], {"Lead": 1, "Analyst": 1})
        self.assertEqual(usage["admissions"], [dict(allowance=32, reserved=2, active=True)])
        self.assertNotIn("only-a-digest", str(usage))
        self.assertEqual(before, self.db.path.read_bytes())

    def configure(self, **options):
        self.start(specimen())
        tools = self.access.tools | {"Lead": (*self.access.tools["Lead"], "request_revision")}
        self.access = replace(self.access, tools=tools, **options)
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)

    def act(self, frame, tool, args):
        result = self.call(frame, tool, args)
        self.assertIsNone(result["result"]["error"], result)
        return result

    def test_brief_stop_is_atomic_and_readable_without_another_debit(self):
        self.configure(stop_after="brief")
        analyst = self.child("Analyst")
        self.act(analyst, "audit_program", capacity(2))
        self.act(self.current(analyst), "publish_brief", trip("l", "r"))
        receipt = self.db.read_terminal("local")
        self.assertEqual(receipt["terminal"], "brief_ready")
        self.assertEqual(receipt["versions"], dict(project=1, draft=1, brief=1))
        self.assertEqual(self.db.read_brief(receipt["receipt_id"], None)["brief"]["journeys"],
                         trip("l", "r")["journeys"])
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.reserve("Lead", "next", "unused")

    def test_topology_stop_remains_distinct_from_gaps(self):
        self.configure(stop_after="topology")
        analyst = self.child("Analyst")
        self.act(analyst, "audit_program", capacity(2))
        self.act(self.current(analyst), "publish_brief", trip("l", "r"))
        self.assertNotIn("terminal", self.session.status())
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        self.act(topo, "predict_access", dict(brief_version=1, method="Frequency", spaces=semantics()))
        broken = organization()
        broken["links"].append(dict(broken["links"][0], kind="indirect"))
        failed = self.call(self.current(topo), "publish_topology", broken)["result"]
        self.assertEqual(failed["error"], "invalid_organization")
        self.assertFalse(failed["published"])
        self.assertNotIn("terminal", self.session.status())
        self.act(self.current(topo), "publish_topology", organization())
        receipt = self.db.read_terminal("local")
        self.assertEqual(receipt["terminal"], "topology_ready")
        self.assertNotIn("feedback", receipt)
        self.assertEqual(receipt["versions"]["topology"], 1)
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.check_budget()

    def test_precheck_corrects_door_before_first_layout(self):
        self.repair_door("Frequency", legacy=False)

    def test_mlp_precheck_and_selection_readback(self):
        self.repair_door("MLP", legacy=False)

    def test_legacy_door_conflict_still_reaches_lead_for_formal_revision(self):
        self.repair_door("Frequency", legacy=True)

    def repair_door(self, method, *, legacy):
        self.start(specimen())
        _, self.access = design_review(assemble()[1])
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        analyst = self.child("Analyst")
        self.act(analyst, "audit_program", capacity(2))
        self.act(self.current(analyst), "publish_brief", trip("l", "r"))
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        released = self.visible(topo)[0]
        self.assertEqual(released["versions"]["brief"], 1)
        self.assertEqual(released["data"]["brief"]["journeys"], trip("l", "r")["journeys"])
        self.act(topo, "predict_access", dict(brief_version=1, method=method, spaces=semantics()))
        self.assertEqual(self.visible(self.current(topo))[0]["data"]["predictions"]["method"], method)
        org = organization()
        org["links"] = [org["links"][0] | dict(kind="window", actors=[])]
        org["reviews"][0].update(decision="reject", reason="只传递，不通人")
        if not legacy:
            rejected = self.call(self.current(topo), "publish_topology", org)
            self.assertEqual(rejected["result"]["error"], "invalid_organization")
            topo = self.current(topo, rejected)
            context = self.visible(topo)[0]
            self.assertEqual(context["versions"]["topology"], 0)
            detail, = context["receipts"][0]["details"]
            self.assertEqual(detail, dict(path="links", code="journey_no_door_path",
                                          actors=["patient"], journey_index=0, room_indices=[1, 0]))
        else:
            seed_legacy_topology(self.session, org)
            topo = self.return_to_topology()
        self.act(topo, "publish_topology", organization())
        self.parent = self.current(self.parent)
        self.assertNotIn("layout", self.visible(self.parent)[0]["data"])
        version = 2 if legacy else 1
        result = self.act(self.child("Layout"), "solve_layout",
                          dict(brief_version=1, topology_version=version, rationale="核验授权路径"))
        self.assertEqual(result["result"]["output"]["status"], "feasible")
        candidate = result["result"]["output"]["candidates"][0]
        self.act(self.current(self.parent), "select_candidate",
                 dict(layout_version=version, candidate_id=candidate["candidate_id"], reason="复核修订后的通行门",
                      pending=candidate["pending"]))
        selected = self.db.read_selection(self.db.read_terminal("local")["receipt_id"], None)
        self.assertEqual(selected["topology"]["method"], method)
        self.assertEqual(selected["versions"]["topology"], version)
        self.assertEqual(selected["selection"]["completed"], False)

    def return_to_topology(self):
        self.parent = self.current(self.parent)
        layout = self.child("Layout")
        params = dict(brief_version=1, topology_version=1, rationale="核验授权路径")
        self.act(layout, "solve_layout", params)
        self.assertNotIn("terminal", self.session.status())
        self.parent = self.current(self.parent)
        feedback = self.visible(self.parent)[0]["data"]["layout"]
        self.assertEqual(feedback["conflicts"][0]["code"], "journey_no_door_path")
        self.assertEqual(feedback["conflicts"][0]["a"], "l")
        self.assertFalse(feedback["candidates"])
        self.act(self.parent, "request_revision", dict(target="Topology", source="layout",
                 source_version=1, reason="患者行程无通行门", affected=["l", "r"]))
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        self.assertEqual(self.visible(topo)[0]["data"]["revision"]["affected"], ["l", "r"])
        self.assertEqual(self.visible(topo)[0]["data"]["revision"]["conflict"], feedback["conflicts"][0])
        return topo
