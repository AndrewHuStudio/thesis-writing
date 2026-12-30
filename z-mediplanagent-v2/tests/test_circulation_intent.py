"""Compare organization intent at publication, actual openings and disclosed feedback."""
from shared.spatial.inputs import read
from shared.spatial.verification import inspect, verify
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_layout_engine_constraints import chain
from test_tools_medigraph import semantics
from agents.layout.layout_engine import solve
from unittest import TestCase


class Travel(TestCase):
    def test_designated_entrance_is_not_interchangeable_with_other_public_doors(self):
        args = chain(3)
        args["topology"]["entrances"][1].update(room="c", actors=["patient"])
        args["topology"]["links"][1].update(actors=["staff"], kind="controlled_door")
        self.assertEqual(solve(**args)["status"], "feasible")
        args["topology"]["journey_routes"] = [dict(journey="out", entrance="north")]
        rejected = solve(**args)
        self.assertEqual(rejected["status"], "infeasible")
        self.assertEqual(rejected["conflicts"][0]["code"], "arrival_no_path")

    def test_exit_or_wrong_actor_is_never_an_origin(self):
        for role, actors in (("exit", ["patient"]), ("staff", ["staff"])):
            with self.subTest(role=role):
                args = chain(2)
                args["site"]["entrances"][1]["role"] = role
                args["topology"]["entrances"][1]["actors"] = actors
                args["topology"]["journey_routes"] = [dict(journey="out", entrance="north")]
                failed = solve(**args)
                self.assertEqual(failed["conflicts"][0]["code"], "arrival_not_authorized")
                self.assertFalse(failed["candidates"])

    def test_waypoints_are_ordered_and_cannot_use_forbidden_shortcuts(self):
        args = chain(4)
        args["brief"]["journeys"][0]["stops"] = ["c", "d"]
        args["topology"]["journey_routes"] = [dict(journey="out", entrance="south", via=["b"])]
        solution = solve(**args)
        self.assertEqual(solution["measurements"]["journey_paths"]["out"], ["a", "b", "c", "d"])
        candidate, = solution["candidates"]
        self.assertEqual(verify(**args, candidate=candidate), candidate["receipt"])
        args["topology"]["journey_routes"][0] = dict(journey="out", entrance="south", avoid=["b"])
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "arrival_no_path")
        with self.assertRaisesRegex(ValueError, "journeys"):
            inspect(read(**args), candidate["geometry"])

    def test_alternate_door_route_bypasses_excluded_space(self):
        args = chain(4)
        args["brief"]["journeys"][0]["stops"] = ["a", "c"]
        links = args["topology"]["links"]
        links.append(links[0] | dict(b="d"))
        args["topology"]["journey_routes"] = [dict(journey="out", avoid=["b"])]
        args["topology"]["waiting_services"] = [dict(room="a", serves=["c"])]
        plan = solve(**args)
        self.assertEqual(plan["measurements"]["journey_paths"]["out"], ["a", "d", "c"])
        self.assertEqual(plan["measurements"]["waiting_paths"]["a"]["c"], ["a", "d", "c"])
        self.assertEqual(verify(**args, candidate=plan["candidates"][0]), plan["candidates"][0]["receipt"])
        links[-1].update(kind="window", actors=[])
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "journey_avoidance")

    def test_shared_destination_retains_distinct_journeys_with_opposite_exclusions(self):
        args = chain(4)
        args["brief"]["journeys"] = [dict(id=jid, actor="patient", stops=["a", "c"]) for jid in ("one", "two")]
        org = args["topology"]
        org["links"].append(org["links"][0] | dict(b="d"))
        org["journey_routes"] = [dict(journey="one", avoid=["b"]), dict(journey="two", avoid=["d"])]
        org["waiting_services"] = [dict(room="a", serves=["c"])]
        measurements = solve(**args)["measurements"]
        self.assertEqual(measurements["waiting_journeys"]["a"]["c"], ["one", "two"])
        self.assertEqual(measurements["journey_paths"], {"one": ["a", "d", "c"], "two": ["a", "b", "c"]})
        self.assertEqual(measurements["waiting_paths"]["a"]["c"], ["a", "d", "c"])

    def test_waiting_service_needs_patient_path_even_if_staff_can_reach_every_room(self):
        args = chain(3)
        args["topology"]["waiting_services"] = [dict(room="a", serves=["b", "c"])]
        result = solve(**args)
        self.assertEqual(result["measurements"]["waiting_paths"]["a"]["c"], ["a", "b", "c"])
        args["topology"]["links"][1].update(kind="controlled_door", actors=["staff"])
        rejected = solve(**args)
        self.assertEqual(rejected["conflicts"][0]["code"], "waiting_service_no_path")
        self.assertNotIn("attempts", rejected["measurements"])

    def test_unknown_or_conflicting_route_references_are_invalid(self):
        for row in (dict(journey="out", via=["a"]), dict(journey="no", entrance="north"),
                    dict(journey="out", avoid=["missing"]), dict(journey="out", entrance="bad"),
                    dict(journey="out", avoid=["a", "a"]), dict(journey="out")):
            with self.subTest(row=row):
                args = chain(2)
                args["topology"]["journey_routes"] = [row]
                self.assertEqual(solve(**args)["status"], "invalid")

    def test_waiting_cannot_claim_only_unrelated_rooms_or_force_direct_contact(self):
        args = chain(4)
        args["brief"]["journeys"][0]["stops"] = ["a", "b", "c"]
        args["topology"]["waiting_services"] = [dict(room="a", serves=["d"])]
        rejected = solve(**args)
        self.assertEqual(rejected["conflicts"][0]["code"], "waiting_service_mismatch")
        args["topology"]["waiting_services"][0]["serves"] = ["c"]
        self.assertEqual(solve(**args)["measurements"]["waiting_paths"]["a"]["c"], ["a", "b", "c"])

    def test_unknown_duplicate_and_self_service_references_are_invalid(self):
        for row in (dict(room="a", serves=["a"]), dict(room="b", serves=["a", "a"]),
                    dict(room="x", serves=["a"]), dict(room="a", serves=[])):
            with self.subTest(row=row):
                args = chain(2)
                args["topology"]["waiting_services"] = [row]
                self.assertEqual(solve(**args)["status"], "invalid")


class Publication(NativeTurns):
    def prepare(self, *, condition="", extra=False):
        self.start(specimen() | dict(commission="应提供接诊、等候。" + condition))
        frame = self.child("Analyst")
        program = capacity(2)
        spaces = semantics()
        if extra:
            program["rooms"].append(dict(program["rooms"][1], id="u", function=extra))
            spaces.append(dict(spaces[1], id="u"))
        self.assertEqual(self.call(frame, "audit_program", program)["result"]["published"], {"draft": 1})
        self.assertEqual(self.call(self.current(frame), "publish_brief", trip("l", "r"))["result"]["published"],
                         {"brief": 1})
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        self.call(topo, "predict_access", dict(brief_version=1, method="Frequency", spaces=spaces))
        return self.current(topo)

    def test_correction_retains_authority_and_service_plan_is_used_by_layout(self):
        frame = self.prepare()
        org = organization() | dict(journey_routes=[dict(journey="visit", entrance="north")],
                                    waiting_services=[dict(room="l", serves=["r"])])
        failed = self.call(frame, "publish_topology", org)
        self.assertEqual(failed["result"]["published"], {})
        corrected = self.current(frame, failed)
        receipt, = self.visible(corrected)[0]["receipts"]
        issue, = receipt["details"]
        self.assertEqual(issue["path"], "journey_routes[0].entrance")
        self.assertEqual(issue["code"], "arrival_not_authorized")
        self.assertEqual(issue["journey_index"], 0)
        self.assertEqual(issue["actors"], ["patient"])
        self.assertNotIn("precheck", receipt)
        org["journey_routes"][0]["entrance"] = "south"
        self.assertEqual(self.call(corrected, "publish_topology", org)["result"]["published"], {"topology": 1})
        self.parent = self.current(self.parent)
        layout = self.child("Layout")
        visible = self.visible(layout)[0]["data"]["topology"]
        self.assertEqual(visible["waiting_services"], org["waiting_services"])
        self.assertEqual(visible["journey_routes"], org["journey_routes"])
        report = self.call(layout, "solve_layout", dict(brief_version=1, topology_version=1, rationale="复核候诊"))
        self.assertEqual(report["result"]["output"]["status"], "feasible")
        measured = self.session.snapshot(("layout",), ()).data["layout"]["measurements"]
        self.assertEqual(measured["waiting_paths"], {"l": {"r": ["l", "r"]}})

    def test_every_named_waiting_room_has_service_even_when_targets_are_shared(self):
        frame = self.prepare(condition="模拟设计委托，两处等候各有明确服务对象。", extra="等候")
        org = organization()
        org["links"].append(org["links"][0] | dict(a="u"))
        org["waiting_services"] = [dict(room="l", serves=["r"])]
        failure = self.call(frame, "publish_topology", org)
        self.assertEqual(failure["result"]["published"], {})
        frame = self.current(frame, failure)
        issue, = self.visible(frame)[0]["receipts"][0]["details"]
        self.assertEqual(issue["code"], "waiting_service_missing")
        self.assertEqual(issue["room_indices"], [2])
        org["waiting_services"].append(dict(room="u", serves=["r"]))
        self.assertEqual(self.call(frame, "publish_topology", org)["result"]["published"], {"topology": 1})

    def test_literal_avoidance_cannot_be_dropped_by_omitting_optional_routes(self):
        frame = self.prepare(condition="患者从等候到接诊，避开辅助间。", extra="辅助间")
        org = organization()
        door, = org["links"]
        org["links"] = [door | {"b": "u"}, door | {"a": "u"}]
        org["reviews"][0]["decision"] = "reject"
        failed = self.call(frame, "publish_topology", org)
        self.assertEqual(failed["result"]["published"], {})
        issue, = self.visible(self.current(frame, failed))[0]["receipts"][0]["details"]
        self.assertEqual(issue["code"], "journey_avoidance")
        self.assertEqual(issue["room_indices"], [1, 0, 2])
        org["links"].append(door)
        org["reviews"][0]["decision"] = "accept"
        self.assertEqual(self.call(self.current(frame, failed), "publish_topology", org)["result"]["published"],
                         {"topology": 1})

    def test_unbound_separation_statement_remains_pending_after_replay(self):
        topo = self.prepare(condition="模拟设计委托，分开普通就诊与污物路径。")
        self.call(topo, "publish_topology", organization())
        self.parent = self.current(self.parent)
        frame = self.child("Layout")
        data = self.visible(frame)[0]["data"]
        self.assertEqual(data["brief"]["spatial_program"]["circulation"]["review_sources"], [1])
        record = self.call(frame, "solve_layout", dict(brief_version=1, topology_version=1, rationale="核验"))
        self.assertIn("circulation_review", record["result"]["output"]["candidates"][0]["pending"])

    def test_unmapped_literal_avoidance_does_not_disappear_as_verified(self):
        topo = self.prepare(condition="患者从等候到接诊，避开辅助间。")
        self.call(topo, "publish_topology", organization())
        self.parent = self.current(self.parent)
        frame = self.child("Layout")
        report = self.call(frame, "solve_layout", dict(brief_version=1, topology_version=1, rationale="核验"))
        self.assertIn("circulation_review", report["result"]["output"]["candidates"][0]["pending"])
