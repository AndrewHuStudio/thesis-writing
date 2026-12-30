"""Use the native four-role protocol with a local, explicitly selected Layout method."""
from core.disclosure import policies
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_tools_medigraph import semantics


class RegionHandoff(NativeTurns):
    def test_frozen_program_to_verified_outdoor_candidate_and_lead_review(self):
        from agents import study_roles
        project = specimen() | dict(commission="应提供接诊、等候。模拟设计委托，保留一处内庭的采光功能。")
        project["layout_site"]["buildable"] = [
            [0, 8], [5.8, 5], [5.8, -5], [0, -8], [-5.8, -5], [-5.8, 5], [0, 8]]
        self.start(project)
        self.roles = study_roles("propagate")
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)

        analyst = self.child("Analyst")
        args = capacity(2)
        for row in args["rooms"]:
            row.update(min_area=36, max_area=36, min_side=3)
        args["assumptions"].append("按功能提出使用面积和短边，尺度待核对")
        self.assertEqual(self.call(analyst, "audit_program", args)["result"]["published"], {"draft": 1})
        published = self.call(self.current(analyst), "publish_brief", trip("l", "r"))
        self.assertEqual(published["result"]["published"], {"brief": 1})
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        self.call(topo, "predict_access", dict(brief_version=1, spaces=semantics(), method="Frequency"))
        self.assertEqual(self.call(self.current(topo), "publish_topology",
                                   organization())["result"]["published"], {"topology": 1})
        self.parent = self.current(self.parent)
        frame = self.child("Layout")
        self.assertNotIn("method", self.visible(frame)[1]["solve_layout"]["properties"])
        response = self.call(frame, "solve_layout", dict(brief_version=1, topology_version=1, rationale="核对内庭"))
        self.assertEqual(response["result"]["published"], {"layout": 1}, response)
        self.parent = self.current(self.parent)
        data = self.visible(self.parent)[0]["data"]["layout"]
        self.assertEqual(data["status"], "feasible", data)
        item, = data["candidates"]
        self.assertNotIn("geometry", item)
        self.assertIn("outdoor_use_review", item["pending"])
        ref = dict(layout_version=1, candidate_id=item["candidate_id"])
        review = self.call(self.parent, "inspect_candidate", ref)["result"]
        self.assertEqual(review["output"]["pending"], item["pending"])
        selection = self.call(self.current(self.parent), "select_candidate",
                              dict(**ref, reason="保留专业复核", pending=item["pending"]))["result"]
        self.assertEqual(selection["output"]["status"], "pending_review")
        self.assertFalse(selection["output"]["completed"])

    def test_four_mutual_interfaces_use_the_bound_geometry_proof_scope(self):
        from agents import build_roles, study_roles
        from core.contracts import Work
        from test_layout_regions import problem_for

        inputs = problem_for("", count=4, minimum=9, maximum=27, size=12)
        inputs["site"]["column_grid"]["max_span"] = 9
        links = inputs["topology"]["links"]
        for a, b in (("0", "2"), ("0", "3"), ("1", "3")):
            links.append(dict(a=a, b=b, kind="wall", actors=[], reason="共墙"))
        data = dict(project=dict(layout_site=inputs["site"]), brief=dict(inputs["brief"], project_version=1))
        versions = dict(brief=1, project=1, predictions=1, topology=1)
        rooms = [dict(semantics()[0], id=str(i)) for i in range(4)]

        def call(role, name, **args):
            tool = next(t for t in role.tools if t.name == name)
            work = Work(role.name, "isolated", "验证接面", role.reads, role.writes, data, versions)
            return tool.run(args, work)

        normal = build_roles()["Topology"]
        predictions = call(normal, "predict_access", brief_version=1, spaces=rooms, method="Frequency")
        data.update(predictions.publish)
        org = inputs["topology"]
        publish = dict(**org, brief_version=1, predictions_version=1, strategy="逐段通行",
                       reviews=[dict(a="0", b="1", decision="accept", reason="通行")])
        options = [org, org | dict(links=links[1:])]
        check = dict(brief_version=1, options=options)
        baseline = call(normal, "compare_organizations", **check)
        self.assertEqual(baseline.output["comparison"][0]["code"], "rectangle_contact_conflict")
        self.assertEqual(call(normal, "publish_topology", **publish).error, "invalid_organization")
        roles = study_roles("propagate")
        first, second = call(roles["Topology"], "compare_organizations", **check).output["comparison"]
        self.assertEqual(first["status"], "necessary_checks_passed")
        self.assertEqual(second["status"], "rejected")
        published = call(roles["Topology"], "publish_topology", **publish)
        self.assertIsNone(published.error)
        data.update(published.publish)
        solved = call(roles["Layout"], "solve_layout", brief_version=1, topology_version=1, rationale="接面复核")
        self.assertEqual(solved.output["status"], "feasible")
        layout = solved.publish["layout"]
        self.assertEqual(len(layout["measurements"]["shared_walls"]), 6)
        self.assertTrue(any(len(r["polygon"]) > 4 for r in layout["candidates"][0]["geometry"]["rooms"]))
        self.assertEqual(call(build_roles()["Topology"], "publish_topology", **publish).error,
                         "invalid_organization")
