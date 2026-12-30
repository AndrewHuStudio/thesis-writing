"""Run the publication gate with native tools, without a provider or saved designs."""
from copy import deepcopy
from dataclasses import replace
import unittest

from agents.layout.layout_engine import solve
from app.launch import assemble
from core.authority import design_review
from core.contracts import Work
from core.data import Denied, fingerprint
from core.disclosure import policies
from core.validation import validate_call
from shared.spatial.inputs import read
from shared.spatial.verification import inspect, verify
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_layout_engine_constraints import chain
from test_tools_medigraph import semantics


class Publication(NativeTurns):
    def prepare(self, program=None, spaces=None, **options):
        self.start(specimen())
        self.access = replace(design_review(assemble()[1])[1], **options)
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        analyst = self.child("Analyst")
        self.call(analyst, "audit_program", program or capacity(2))
        self.call(self.current(analyst), "publish_brief", trip("l", "r"))
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        prediction = self.call(topo, "predict_access", dict(brief_version=1, method="Frequency",
                                                            spaces=spaces or semantics()))
        self.assertEqual(prediction["result"]["published"], {"predictions": 1})
        return self.current(topo)

    def test_indirect_without_intermediate_blocks_publication_not_correction(self):
        topo = self.prepare()
        args = organization()
        args["links"].append(args["links"][0] | {"kind": "indirect", "reason": "另经中间空间"})
        before, prior = deepcopy(args), self.session.status()
        record = self.call(topo, "publish_topology", args)
        result = record["result"]
        self.assertEqual(result["error"], "invalid_organization")
        self.assertEqual(result["published"], {})
        self.assertEqual(args, before)
        self.assertEqual(self.session.status(), prior)
        self.assertEqual(result["output"]["issues"][0]["code"], "indirect_no_path")
        view = self.visible(self.current(topo, record))[0]
        receipt, = view["receipts"]
        self.assertEqual(receipt["details"], [dict(path="links[1].kind", code="indirect_no_path",
                                                  room_indices=[1, 0], kind="indirect", actors=["patient"])])
        self.assertNotIn("另经中间空间", str(receipt))
        self.assertNotIn("precheck", receipt)
        forged = deepcopy(record)
        forged["result"]["output"]["issues"][0]["room_indices"] = [0, 1]
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.raw(self.current(topo, forged))
        updated = self.call(self.current(topo, record), "publish_topology", organization())
        self.assertEqual(updated["result"]["published"], {"topology": 1})
        self.parent = self.current(self.parent)
        layout = self.child("Layout")
        solved = self.call(layout, "solve_layout", dict(brief_version=1, topology_version=1,
                                                       rationale="仅要求直通，复核原行程"))
        candidate, = solved["result"]["output"]["candidates"]
        self.assertEqual(len(candidate["checks"]), 9)
        self.assertTrue(all(candidate["checks"].values()))

    def test_less_permissive_scope_gets_code_without_locations_or_raw_proof(self):
        topo = self.prepare(diagnostic_scope="role_context_and_tools")
        args = organization()
        args["links"].append(args["links"][0] | {"kind": "indirect"})
        record = self.call(topo, "publish_topology", args)
        receipt, = self.visible(self.current(topo, record))[0]["receipts"]
        self.assertEqual(receipt["issues"], ["indirect_no_path"])
        self.assertEqual(set(receipt), {"name", "revision", "published", "category", "issues"})

    def test_rectangle_feedback_locates_all_six_pairs_without_copying_reasons(self):
        program = capacity(2)
        spaces = semantics()
        for rid in ("east", "west"):
            program["rooms"].append(dict(program["rooms"][1], id=rid))
            spaces.append(dict(spaces[1], id=rid))
        topo = self.prepare(program, spaces)
        org = organization()
        door = org["links"][0]
        org["links"].extend([dict(door, b="east"), dict(door, b="west", kind="controlled_door")])
        for a, b, kind in (("east", "west", "wall"), ("r", "west", "wall"), ("r", "east", "window")):
            org["links"].append(dict(a=a, b=b, kind=kind, actors=[], reason="未发布的接面理由"))
        record = self.call(topo, "publish_topology", org)
        receipt, = self.visible(self.current(topo, record))[0]["receipts"]
        self.assertEqual(receipt["issues"], ["rectangle_contact_conflict"])
        self.assertEqual(receipt["remaining"], 6)
        self.assertEqual([d["room_indices"] for d in receipt["details"]],
                         [[1, 0], [1, 2], [1, 3], [2, 3], [0, 3], [0, 2]])
        self.assertEqual([d["kind"] for d in receipt["details"]], [e["kind"] for e in org["links"]])
        self.assertNotIn("未发布的接面理由", str(receipt))
        self.assertFalse(receipt["published"])

    def test_area_failure_cannot_be_repaired_by_changing_topology(self):
        args = capacity(2)
        args["rooms"][0].update(min_area=3000, max_area=3200)
        topo = self.prepare(args)
        record = self.call(topo, "publish_topology", organization())
        proof = record["result"]["output"]["precheck"]
        self.assertEqual(proof["conflict"]["owner"], "Analyst")
        self.assertEqual(proof["measurements"]["minimum_area"], 3020)
        receipt, = self.visible(self.current(topo, record))[0]["receipts"]
        self.assertEqual(receipt["issues"], ["minimum_exceeds_buildable"])
        detail, = receipt["details"]
        self.assertEqual(detail["path"], "brief_version")
        self.assertAlmostEqual(detail["difference"], 3020 - proof["measurements"]["buildable_area"], places=3)
        self.assertFalse(record["result"]["published"])


class NecessaryConditions(unittest.TestCase):
    def publish(self, example):
        role = assemble()[0]["Topology"]
        tool = next(t for t in role.tools if t.name == "publish_topology")
        brief = example["brief"] | dict(project_version=3)
        args = example["topology"] | dict(strategy="按任务组织", brief_version=4, predictions_version=7,
                                          reviews=[dict(a="a", b="b", decision="accept", reason="患者通行")])
        predictions = dict(brief_version=4, brief_digest=fingerprint(brief), method="MLP",
                           candidates=[dict(a="a", b="b"), dict(a="a", b="c")])
        work = Work(role.name, "test", "组织评议", role.reads, role.writes,
                    dict(project=dict(layout_site=example["site"]), brief=brief, predictions=predictions),
                    dict(project=3, brief=4, predictions=7))
        validate_call(tool.schema, args)
        before = deepcopy((args, work))
        result = tool.run(args, work)
        self.assertEqual((args, work), before)
        return result

    def check_conflict(self, example, code):
        result = self.publish(example)
        self.assertEqual(result.error, "invalid_organization")
        self.assertFalse(result.publish)
        proof = result.output["precheck"]
        self.assertEqual([proof[k + "_version"] for k in ("project", "brief", "predictions")], [3, 4, 7])
        self.assertEqual(proof["conflict"]["code"], code)
        self.assertEqual([proof["conflict"]], solve(**example)["conflicts"])
        return result.output["issues"]

    def test_only_declared_segments_count_and_all_implicated_links_are_located(self):
        example = chain(4)
        links = example["topology"]["links"]
        links.extend([dict(links[0], a="c", b="a", kind="wall", actors=[]),
                      dict(links[0], a="d", b="a", kind="window", actors=[]),
                      dict(links[0], b="c", kind="indirect")])
        accepted = self.publish(example)
        self.assertEqual(accepted.publish["topology"]["links"], links)
        self.assertEqual(accepted.output["unreviewed"], 1)
        self.assertNotIn("status", accepted.output)
        links.append(dict(links[0], b="d", a="b", kind="wall", actors=[]))
        issues = self.check_conflict(example, "rectangle_contact_conflict")
        self.assertEqual([i["path"] for i in issues], [f"links[{n}].kind" for n in (0, 1, 2, 3, 4, 6)])
        self.assertEqual([i["room_indices"] for i in issues], [[0, 1], [1, 2], [2, 3], [2, 0], [3, 0], [1, 3]])
        self.assertEqual(issues[4]["kind"], "window")

    def test_paths_are_checked_per_actor_and_per_leg(self):
        example = chain(3)
        example["brief"]["journeys"][0]["stops"].append("c")
        example["topology"]["links"][1].update(kind="controlled_door", actors=["staff"])
        issue, = self.check_conflict(example, "journey_no_door_path")
        self.assertEqual(issue["journey_index"], 0)
        self.assertEqual(issue["room_indices"], [1, 2])
        self.assertEqual(issue["actors"], ["patient"])
        example["brief"]["journeys"].clear()
        example["topology"]["links"][1].update(kind="window", actors=[])
        issue, = self.check_conflict(example, "room_without_entry_path")
        self.assertEqual(issue["room_indices"], [2])

    def test_exit_only_access_cannot_satisfy_entry_coverage(self):
        example = chain(2)
        example["site"]["entrances"][0]["role"] = "exit"
        issue, = self.check_conflict(example, "room_without_entry_path")
        # The other entrance permits staff in b, but only patients may use the door.
        self.assertEqual(issue["room_indices"], [0])

    def test_exit_keeps_its_physical_door_and_replay_checks_direction(self):
        example = chain(2)
        site = example["site"]
        site["entrances"][1]["role"] = "exit"
        self.assertIn("topology", self.publish(example).publish)
        candidate, = solve(**example)["candidates"]
        self.assertEqual(verify(**example, candidate=candidate), candidate["receipt"])
        geometry = deepcopy(candidate["geometry"])
        by_id = {entry["id"]: entry for entry in geometry["entrances"]}
        self.assertEqual(by_id["north"]["role"], "exit")
        # Remove the sole arrival function while keeping both external openings.
        site["entrances"][0]["role"] = by_id["south"]["role"] = "exit"
        with self.assertRaisesRegex(ValueError, "journeys"):
            inspect(read(**example), geometry)

    def test_unsupported_representation_does_not_become_a_negative_proof(self):
        example = chain(3)
        example["brief"]["rooms"][0]["min_side"] = 3.0001
        result = self.publish(example)
        self.assertTrue(result.publish)
        self.assertNotIn("status", result.output)
        self.assertEqual(solve(**example)["status"], "unknown")

    def test_unauthorized_link_precedes_spatial_checks(self):
        example = chain(3)
        example["topology"]["links"][0].update(actors=["clean"])
        result = self.publish(example)
        self.assertEqual(result.error, "invalid_organization")
        self.assertNotIn("precheck", result.output)
        self.assertEqual(result.output["issues"][0]["code"], "unauthorized_passage")

    def test_layout_room_limit_is_not_a_publication_rule(self):
        example = chain(600)
        for room in example["brief"]["rooms"]:
            room.update(min_area=2, max_area=3)
        org = self.publish(example).publish["topology"]
        self.assertEqual(org["links"], example["topology"]["links"])
        result = solve(**example)
        self.assertEqual((result["status"], result["conflicts"][0]["code"]), ("unknown", "room_budget"))

    def test_equal_area_is_allowed_but_a_small_exact_excess_is_not(self):
        example = chain(3)
        site = example["site"]
        site["redline"] = site["buildable"] = [[0, 0], [6, 0], [6, 6], [0, 6]]
        for entry, point in zip(site["entrances"], ([3, 0], [3, 6])):
            entry["point"] = point
        self.assertTrue(self.publish(example).publish)
        example["brief"]["rooms"][1]["min_area"] = 12.00000001
        self.check_conflict(example, "minimum_exceeds_buildable")

    def test_malformed_input_is_neither_a_proof_nor_a_publication(self):
        example = chain(3)
        example["brief"]["rooms"][0]["max_area"] = 1
        result = self.publish(example)
        self.assertEqual(result.error, "invalid_input")
        self.assertFalse(result.publish)
        self.assertEqual(result.output["issues"], [dict(path="$", code="geometry_input")])
