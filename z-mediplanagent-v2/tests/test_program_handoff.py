"""Check the actual group interfaces, outdoor requirements and pending area review."""
from copy import deepcopy
from dataclasses import replace

from core.authority import design_review
from core.engine import catalog
from core.data import Denied, decode
from core.disclosure import policies
from core.host import MODEL
from core.provider import body
from core.runtime import first_messages
from shared.spatial_program import group_interfaces
from shared.spatial.inputs import read
from shared.spatial.verification import inspect
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from agents.layout.layout_engine import solve
from test_tools_medigraph import semantics


class ProgramHandoff(NativeTurns):
    def test_indirect_access_is_not_a_physical_group_interface(self):
        item = dict(department="接诊", groups=[dict(group="门诊", room_indices=[0, 1])])
        brief = dict(rooms=[dict(id=r) for r in "abc"], audit=dict(spatial_program=dict(departments=[item])))
        links = [dict(a="a", b="b", kind="door"), dict(a="b", b="c", kind="window"),
                 dict(a="a", b="c", kind="indirect")]
        row, = group_interfaces(brief, dict(links=links, entrances=[]))
        self.assertEqual(row["link_indices"], [1])
        self.assertEqual(row["indirect_link_indices"], [2])

    def organization(self, extra):
        self.start(specimen() | dict(commission="应提供接诊、等候。" + extra))
        self.access = replace(design_review(catalog(self.roles))[1], autonomous=True)
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        analyst = self.child("Analyst")
        args = capacity(2)
        args["rooms"][0]["group"] = "接诊组"
        args["rooms"][1]["group"] = "公共服务"
        self.assertEqual(self.call(analyst, "audit_program", args)["result"]["published"], {"draft": 1})
        frozen = self.call(self.current(analyst), "publish_brief", trip("l", "r"))
        self.assertEqual(frozen["result"]["published"], {"brief": 1})
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        self.call(topo, "predict_access", dict(brief_version=1, spaces=semantics(), method="Frequency"))
        record = self.call(self.current(topo), "publish_topology", organization())
        self.assertEqual(record["result"]["published"], {"topology": 1})
        self.parent = self.current(self.parent)
        return self.child("Layout")

    def solve(self, frame):
        return self.call(frame, "solve_layout", dict(brief_version=1, topology_version=1, rationale="复核面积与室外功能"))

    def test_cross_group_links_and_entry_reach_layout_with_current_versions(self):
        frame = self.organization("本次拟设计的单层面积策划目标为100至120m²。")
        visible, _ = self.visible(frame)
        org = visible["data"]["topology"]
        group = visible["data"]["brief"]["spatial_program"]["departments"][0]["groups"][0]
        self.assertEqual(group, dict(group="接诊组", room_indices=[0]))
        self.assertEqual(visible["data"]["brief"]["rooms"][0]["min_area"], 14)
        self.assertEqual(org["group_interfaces"], [
            dict(department="诊疗", group="接诊组", link_indices=[0], entrance_indices=[1]),
            dict(department="公共", group="公共服务", link_indices=[0], entrance_indices=[0])])
        self.assertEqual(org["links"], organization()["links"])
        self.assertEqual(visible["data"]["brief"]["spatial_program"]["floor"]["gross_status"], "unverified")
        altered = decode(frame.messages[1]["content"])
        altered["data"]["topology"]["group_interfaces"][0]["entrance_indices"] = [0]
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            body(MODEL, first_messages(self.prompts["Layout"], altered), frame.definitions,
                 policy=self.wires["Layout"])
        candidate, = self.solve(frame)["result"]["output"]["candidates"]
        self.assertIn("gross_area_review", candidate["pending"])
        self.parent = self.current(self.parent)
        context, _ = self.visible(self.parent)
        self.assertEqual(context["data"]["layout"]["candidates"], [candidate])
        review = self.call(self.parent, "inspect_candidate", dict(layout_version=1, candidate_id=candidate["candidate_id"]))
        self.assertEqual(review["result"]["output"]["pending"], candidate["pending"])

    def test_required_outdoor_geometry_cannot_disappear_after_passing_precheck(self):
        frame = self.organization("模拟设计委托，保留两处内庭和一处后院。")
        program = self.visible(frame)[0]["data"]["brief"]["spatial_program"]
        self.assertEqual([s["count"] for s in program["outdoor"]["spaces"]], [2, 1])
        report = self.solve(frame)["result"]["output"]
        self.assertEqual((report["status"], report["blocked"], report["candidates"]), ("unknown", False, []))
        self.assertEqual(report["conflicts"], [dict(owner="Layout", code="outdoor_geometry",
                                                    category="representation")])
        lead, tools = self.visible(self.current(self.parent))
        self.assertNotIn("select_candidate", tools)
        self.assertEqual(lead["data"]["layout"], report)
        self.assertNotIn("attempts", self.session.snapshot(("layout",), ()).data["layout"]["measurements"])
        # Positive control: same room and door inputs without the outdoor requirement.
        brief = deepcopy(frame.turn.data["brief"])
        brief.pop("audit")
        org = organization()
        site = self.project["layout_site"]
        indoor, = solve(site=site, brief=brief, topology=org)["candidates"]
        with self.assertRaisesRegex(ValueError, "outdoor_geometry"):
            inspect(read(site, frame.turn.data["brief"], frame.turn.data["topology"]), indoor["geometry"])
