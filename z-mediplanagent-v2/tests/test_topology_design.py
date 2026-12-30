"""Verified room schedules support design decisions with or without model candidates."""
import unittest

from core.data import fingerprint
from core.engine import use_tool
from core.validation import InvalidArguments
from shared.medigraph import REPOSITORY, RUN_HASH
import test_agents_integration as business
import test_topology_precheck as precheck
from test_agents_commission import NativeTurns
from test_core_feedback import capacity
from test_tools_medigraph import semantics


def independent():
    return {k: v for k, v in business.organization().items() if k not in ("predictions_version", "reviews")} | {
        "strategy": "本次按患者就诊行程独立组织，南侧候诊直达诊室，北侧医护单独进入。",
        "journey_routes": [dict(journey="v", entrance="south")],
        "waiting_services": [dict(room="l", serves=["r"])]}


def grouped(rooms):
    return [dict(room_indices=indices, **{k: v for k, v in row.items() if k != "id"})
            for indices, row in zip(([0], list(range(1, rooms))), semantics())]


class DesignPublication(unittest.TestCase):
    setUp = business.BusinessTools.setUp
    save = business.BusinessTools.save
    brief = business.BusinessTools.brief
    predict = business.BusinessTools.predict

    def call(self, name, tool, args, *, prior=None):
        if tool != "publish_design_organization":
            return business.BusinessTools.call(self, name, tool, args, prior=prior)
        goal = next(d.goal for d in self.roles["Lead"].delegations if d.tools == (tool,))
        role = self.roles[name]
        turn = prior or self.session.snapshot(role.reads, role.writes)
        return use_tool(self.session, self.access, role, tool, args, turn, "design", goal, self.session.status)

    def test_independent_design_preserves_journeys_for_layout_without_fabricated_prediction(self):
        self.brief()
        args = independent()
        result = self.call("Topology", "publish_design_organization", args)
        self.assertEqual(result["published"], {"topology": 1})
        self.assertEqual(result["output"], dict(links=1, reviewed=0, unreviewed=0))
        data = self.session.snapshot(("brief", "predictions", "topology"), ()).data
        self.assertNotIn("predictions", data)
        self.assertEqual(data["topology"], args | dict(method="AI_design", reviews=[], project_version=1,
                                                       brief_digest=fingerprint(data["brief"])))
        self.assertEqual(self.session.provenance("topology")["dependencies"],
                         {"project": 1, "draft": 1, "brief": 1})
        self.save("Layout", "solve_layout",
                  dict(brief_version=1, topology_version=1, rationale="核对南侧候诊到诊室的患者路径"), "layout")
        layout = self.session.snapshot(("layout",), ()).data["layout"]
        self.assertEqual(layout["status"], "feasible")
        self.assertEqual(layout["measurements"]["journey_paths"]["v"], ["l", "r"])
        self.assertEqual(layout["measurements"]["waiting_paths"]["l"]["r"], ["l", "r"])

    def test_current_candidates_require_review_before_any_publication(self):
        self.predict()
        denied = self.call("Topology", "publish_design_organization", independent())
        self.assertEqual(denied["published"], {})
        self.assertEqual(denied["output"]["issues"], [dict(path="brief_version", code="prediction_review_required")])
        self.save("Topology", "publish_topology", business.organization(), "topology")

    def test_grouped_semantics_are_expanded_in_brief_order_before_scoring(self):
        self.brief()
        args = dict(brief_version=1, method="Frequency", semantic_groups=grouped(2)[::-1])
        response = self.call("Topology", "predict_access", args)
        self.assertEqual(response["published"], {"predictions": 1})
        self.assertEqual(response["output"]["spaces"], semantics())
        explicit = self.call("Topology", "predict_access", self.prediction)
        self.assertEqual(response["output"], explicit["output"])
        self.assertFalse(explicit["published"])
        with self.assertRaises(InvalidArguments):
            self.call("Topology", "predict_access", args | self.prediction)

    def test_no_partial_schedule_or_fabricated_prediction_can_be_submitted(self):
        for publish, args in (("predict_access", self.prediction), ("publish_design_organization", independent())):
            rejected = self.call("Topology", publish, args)
            self.assertEqual((rejected["error"], rejected["output"]["key"]), ("missing_dependency", "brief"))
        self.brief()
        for indices in ([0], [2], [0, 1]):
            groups = grouped(2)
            groups[1]["room_indices"] = indices
            result = self.call("Topology", "predict_access", dict(brief_version=1, semantic_groups=groups))
            self.assertEqual((result["error"], result["published"]), ("space_mismatch", {}))
        missing = self.call("Topology", "predict_access", dict(brief_version=1, semantic_groups=grouped(2)[:1]))
        self.assertEqual(missing["error"], "space_mismatch")
        self.assertEqual(missing["output"]["missing"], ["l"])
        for patch in (dict(reviews=[]), dict(predictions_version=1), dict(method="MLP")):
            with self.assertRaises(InvalidArguments):
                self.call("Topology", "publish_design_organization", independent() | patch)
        self.assertEqual(self.session.status()["versions"], {"project": 1, "draft": 1, "brief": 1})

    def test_changed_draft_invalidates_both_paths_until_brief_is_reissued(self):
        self.predict()
        self.save("Analyst", "audit_program", dict(project_version=1, draft_version=1, replace_ids=["r"],
                  rooms=[self.args["rooms"][0] | {"min_area": 15}]), "draft", 2)
        for name, args in (("publish_topology", business.organization()),
                           ("publish_design_organization", independent()), ("predict_access", self.prediction)):
            self.assertEqual(self.call("Topology", name, args)["error"], "missing_dependency")
        self.save("Analyst", "publish_brief", self.trip | {"draft_version": 2}, "brief", 2)
        old = self.call("Topology", "publish_design_organization", independent())
        self.assertEqual(old["error"], "stale_version")
        self.save("Topology", "publish_design_organization", independent() | {"brief_version": 2}, "topology")
        self.assertNotIn("predictions", self.session.snapshot(("predictions",), ()).data)

    def test_independent_precheck_keeps_the_actual_version_without_a_prediction_number(self):
        self.brief()
        wrong_entry = independent() | {"journey_routes": [dict(journey="v", entrance="north")]}
        result = self.call("Topology", "publish_design_organization", wrong_entry)
        self.assertEqual((result["error"], result["published"]), ("invalid_organization", {}))
        proof = result["output"]["precheck"]
        self.assertEqual((proof["project_version"], proof["brief_version"]), (1, 1))
        self.assertEqual(proof["conflict"]["code"], "arrival_not_authorized")
        self.assertNotIn("predictions_version", proof)

    def test_grouped_links_are_individually_authorized_and_persist_as_plain_pairs(self):
        self.args["rooms"].append(dict(self.args["rooms"][1], id="w", function="辅助等候"))
        self.brief()
        args = independent()
        args["links"][0]["b"] = ["r", "w"]
        result = self.call("Topology", "publish_design_organization", args)
        self.assertEqual(result["output"], dict(links=2, reviewed=0, unreviewed=0))
        org = self.session.snapshot(("topology",), ()).data["topology"]
        self.assertEqual(org["links"], [args["links"][0] | {"b": room} for room in ("r", "w")])
        self.assertEqual(args["links"][0]["b"], ["r", "w"])
        args["links"][0].update(a="r", b=["l", "w"], actors=["staff"])
        denied = self.call("Topology", "publish_design_organization", args)
        self.assertFalse(denied["published"])
        self.assertEqual({r["code"] for r in denied["output"]["issues"]}, {"unauthorized_passage"})
        self.assertEqual({r["path"] for r in denied["output"]["issues"]}, {"links[0].actors"})
        self.assertEqual(self.session.snapshot(("topology",), ()).data["topology"], org)

    def frozen(self, groups):
        run = REPOSITORY / "m-MediGraph/experiments/phase09-independent/frozen/20261207/run.json"
        if not run.is_file():
            self.skipTest("frozen MediGraph research data not installed")
        result = self.call("Topology", "predict_access", dict(brief_version=1, semantic_groups=groups))
        if result["error"] == "model_unavailable":
            self.skipTest("frozen MediGraph environment not installed")
        self.assertEqual(result["published"], {"predictions": 1}, result["error"])
        evidence = result["output"]
        self.assertEqual((evidence["method"], evidence["run_sha256"]), ("MLP", RUN_HASH))
        return evidence

    def test_design_rejects_direct_candidate_and_supplies_missing_consultation_link_to_layout(self):
        self.args["rooms"].extend(dict(self.args["rooms"][1], id=rid, name=name, function=name)
                                  for rid, name in (("u", "分诊厅"), ("w", "辅助等候")))
        self.brief()
        evidence = self.frozen(grouped(4))
        suggestions = {frozenset((r["a"], r["b"])) for r in evidence["candidates"]}
        self.assertIn(frozenset(("l", "r")), suggestions)
        self.assertNotIn(frozenset(("u", "r")), suggestions)
        args = independent() | dict(
            strategy="候诊和辅助等候各自通向分诊厅，患者经分诊进入诊室。",
            predictions_version=1,
            reviews=[dict(a="l", b="r", decision="reject", reason="到诊患者须先经过分诊厅"),
                     dict(a="l", b="u", decision="accept", reason="引导患者进入分诊厅")],
            links=[dict(a="u", b=["l", "w"], kind="door", actors=["patient"], reason="分别联系等候区域"),
                   dict(a="u", b="r", kind="door", actors=["patient"], reason="分诊后进入诊室")])
        result = self.call("Topology", "publish_topology", args)
        self.assertEqual(result["output"], dict(links=3, reviewed=2, unreviewed=2))
        self.save("Layout", "solve_layout",
                  dict(brief_version=1, topology_version=1, rationale="核对经分诊厅到诊室的路线"), "layout")
        view = self.session.snapshot(("layout", "topology", "predictions"), ()).data
        self.assertEqual(view["predictions"], evidence)
        self.assertEqual(view["topology"]["method"], "MLP")
        self.assertEqual(view["topology"]["reviews"], args["reviews"])
        layout = view["layout"]
        self.assertEqual(layout["status"], "feasible")
        self.assertEqual(layout["measurements"]["journey_paths"]["v"], ["l", "u", "r"])

    def test_large_grouped_schedule_is_scored_as_one_complete_graph(self):
        self.args["rooms"].extend(dict(self.args["rooms"][1], id=f"w{i}") for i in range(188))
        self.brief()
        evidence = self.frozen(grouped(190))
        self.assertEqual([s["id"] for s in evidence["spaces"]], [r["id"] for r in self.args["rooms"]])
        self.assertEqual((evidence["scored_pairs"], evidence["budget"]), (190 * 189 // 2, 190))


class GroupedCorrections(NativeTurns):
    prepare = precheck.Publication.prepare

    def test_failed_contacts_remain_distinct_in_the_next_topology_turn(self):
        program, spaces = capacity(2), semantics()
        for rid in ("east", "west"):
            program["rooms"].append(dict(program["rooms"][1], id=rid))
            spaces.append(dict(spaces[1], id=rid))
        topo = self.prepare(program, spaces)
        args = business.organization()
        args["links"][0]["b"] = ["r", "east", "west"]
        args["links"].extend(dict(a=a, b=b, kind="wall", actors=[], reason="拟检验共墙")
                             for a, b in (("east", "west"), ("r", ["east", "west"])))
        rejected = self.call(topo, "publish_topology", args)
        receipt, = self.visible(self.current(topo, rejected))[0]["receipts"]
        self.assertFalse(receipt["published"])
        self.assertEqual(receipt["issues"], ["rectangle_contact_conflict"])
        self.assertEqual([r["path"] for r in receipt["details"]],
                         ["links[0].b[0]", "links[0].b[1]", "links[0].b[2]",
                          "links[1].kind", "links[2].b[0]", "links[2].b[1]"])
