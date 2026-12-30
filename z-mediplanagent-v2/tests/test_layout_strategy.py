"""No external model or stored tasks. Policy choices are local to the study roles."""
from copy import deepcopy
from dataclasses import replace
import unittest

from agents import study_roles
from agents.layout.layout_engine.study import explore
from core.authority import design_review
from core.disclosure import policies
from core.engine import catalog
from shared.geometry import unresolved_summary
from shared.spatial.verification import verify
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_layout_adaptive import mixed_bays
from test_layout_partition import ring_task
from test_layout_regions import problem_for
from test_tools_medigraph import semantics


class Strategy(unittest.TestCase):
    def test_dispatch_honours_outdoor_requirements_and_uses_one_budget(self):
        indoor = problem_for("", count=6, maximum=9, size=12)
        for problem, strategy in [(indoor, "contact"), (ring_task(), "uniform")]:
            result = explore(**problem, method="auto")
            self.assertEqual(result["status"], "feasible")
            self.assertEqual(result["measurements"]["strategy"], strategy)
            c, = result["candidates"]
            self.assertEqual(verify(**problem, candidate=c), c["receipt"])
        limited = explore(**indoor, method="auto", attempt_limit=3)
        self.assertEqual(limited["status"], "unknown")
        self.assertEqual(limited["measurements"]["attempts"], 3)
        self.assertFalse(limited["candidates"])

    def test_real_groups_survive_search_without_an_envelope_or_inferred_doors(self):
        data = mixed_bays()
        data["brief"]["rooms"][1]["group"] = "分诊"
        before = deepcopy(data)
        result = explore(**data, method="auto")
        self.assertEqual(result["status"], "feasible")
        evidence = result["measurements"]["group_interfaces"]
        self.assertEqual(evidence, [dict(a="0", b="1", kind="door", length=3.0)])
        self.assertEqual(data, before)

    def test_frontage_is_one_continuous_wall_with_an_explicit_minimum(self):
        data = ring_task()
        result = explore(**data, method="adaptive", faces=[(0,0,"1",3000)])
        self.assertEqual(result["status"], "feasible")
        impossible = explore(**data, method="adaptive", faces=[(0,0,"1",3001)], pitches=[(3000,3000)])
        self.assertEqual(impossible["status"], "unknown")
        self.assertEqual(impossible["candidates"], [])
        self.assertGreater(impossible["measurements"]["exclusions"]["opening_length"], 0)

    def test_program_area_is_not_a_bound_without_a_verified_short_side(self):
        p = problem_for("", count=6, minimum=1.96, maximum=1.96, size=12)
        for room in p["brief"]["rooms"]:
            room["min_side"] = 1.4
        for link in p["topology"]["links"]:
            link["a"] = "0"
        result = explore(**p, method="auto")
        self.assertEqual(result["status"], "unknown")
        item, = result["conflicts"]
        self.assertEqual(item["code"], "wall_capacity")
        self.assertEqual((item["required_mm"], item["upper_mm"]), (6510,5600))
        public = unresolved_summary(item)
        self.assertNotIn("upper_mm", public)
        self.assertEqual(public["room_index"], 0)
        self.assertIsNone(unresolved_summary(public | {"room_index": False}))
        del p["brief"]["rooms"][0]["min_side"]
        r = explore(**p, method="auto", attempt_limit=8)
        self.assertFalse(any(c["code"] == "wall_capacity" for c in r["conflicts"]))


class Feedback(NativeTurns):
    def test_layout_evidence_drives_reorganization_and_review_of_the_same_brief(self):
        self.start(specimen())
        self.roles = study_roles("auto")
        self.access = replace(design_review(catalog(self.roles))[1], autonomous=True)
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        rooms = capacity(2)
        spaces = semantics()
        for key in "abcd":
            rooms["rooms"].append(dict(rooms["rooms"][1], id=key))
            spaces.append(dict(spaces[1], id=key))
        for row in rooms["rooms"]:
            row.update(min_area=1.96, max_area=1.96, min_side=1.4)
        rooms["assumptions"].append("按独立测试条件核对各单元的短边和面积")
        analyst = self.child("Analyst")
        published = self.call(analyst, "audit_program", rooms)["result"]
        self.assertEqual(published["published"], {"draft": 1}, published)
        self.call(self.current(analyst), "publish_brief", trip("l", "r"))
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        self.call(topo, "predict_access", dict(brief_version=1, method="Frequency", spaces=spaces))
        org = organization()
        first = org["links"][0]
        org["links"].extend(dict(first, a="r", b=k) for k in "abcd")
        self.call(self.current(topo), "publish_topology", org)
        self.parent = self.current(self.parent)
        request = dict(brief_version=1, topology_version=1, rationale="复核墙长与接面")
        self.call(self.child("Layout"), "solve_layout", request)
        self.parent = self.current(self.parent)
        public, tools = self.visible(self.parent)
        report = public["data"]["layout"]
        self.assertNotIn("select_candidate", tools)
        self.assertEqual((report["status"], report["candidates"]), ("unknown", []))
        issue, = report["conflicts"]
        self.assertEqual(issue, dict(owner="Layout", code="wall_capacity", category="representation",
                                     scope="prototype_openings", room_index=0, interface_count=5))
        change = dict(target="Topology", source="layout", source_version=1, affected=["r"],
                      reason="保留原业务站点，调整新增的可协商联系")
        wrong = self.call(self.parent, "request_revision", change | dict(affected=["l"]))
        self.assertEqual(wrong["result"]["error"], "revision_pending")
        self.parent = self.current(self.parent)
        self.assertEqual(self.call(self.parent, "request_revision", change)["result"]["published"], {"revision": 1})
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        self.assertEqual(self.visible(topo)[0]["data"]["revision"]["unresolved"], issue)
        revised = organization()
        revised["links"].extend(dict(first, a=a, b=b) for a,b in zip("rabc", "abcd"))
        published = self.call(topo, "publish_topology", revised)["result"]
        self.assertEqual(published["published"], {"topology": 2}, published)
        self.parent = self.current(self.parent)
        solved = self.call(self.child("Layout"), "solve_layout", request | dict(topology_version=2))["result"]
        self.assertEqual(solved["output"]["status"], "feasible", solved)
        self.parent = self.current(self.parent)
        item, = self.visible(self.parent)[0]["data"]["layout"]["candidates"]
        ref = dict(layout_version=2, candidate_id=item["candidate_id"])
        self.assertEqual(self.call(self.parent, "inspect_candidate", ref)["result"]["output"]["checks"],
                         item["checks"])
        current = self.session.snapshot(("layout", "brief"), ()).data
        self.assertEqual(current["layout"]["brief_version"], 1)
        self.assertEqual(current["brief"]["rooms"], rooms["rooms"])
        self.assertEqual(len(current["layout"]["candidates"][0]["geometry"]["openings"]), 5)
        self.assertEqual(current["layout"]["measurements"]["journey_paths"]["visit"], ["l", "r"])
