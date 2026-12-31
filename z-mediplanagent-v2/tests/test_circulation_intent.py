"""Compare organization intent at publication, actual openings and disclosed feedback."""
from services.geometry.inputs import read
from services.geometry.verification import inspect, verify
from test_layout_engine_constraints import chain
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

    def test_departure_from_served_room_via_waiting_area_is_not_another_visit(self):
        args = chain(3)
        org, brief = args["topology"], args["brief"]
        org["waiting_services"] = [dict(room="b", serves=["c"])]
        brief["journeys"][0]["stops"] = ["c", "b", "a"]
        solution = solve(**args)
        self.assertEqual(solution["status"], "feasible", solution["conflicts"])
        values = solution["measurements"]
        self.assertEqual(values["journey_paths"]["out"], ["c", "b", "a"])
        self.assertEqual(values["waiting_paths"]["b"]["c"], ["b", "c"])
        self.assertEqual(values["waiting_journeys"]["b"]["c"], [])
        self.assertEqual(verify(**args, candidate=solution["candidates"][0]), solution["candidates"][0]["receipt"])
        args["site"]["entrances"][0]["role"] = "staff"
        org["entrances"][0].update(actors=["staff"])
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "waiting_service_mismatch")

    def test_departure_still_needs_an_actual_service_and_patient_door_path(self):
        args = chain(4)
        args["brief"]["journeys"][0]["stops"] = ["c", "b", "a"]
        args["topology"]["waiting_services"] = [dict(room="b", serves=["d"])]
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "waiting_service_mismatch")
        args["topology"]["waiting_services"][0]["serves"] = ["c"]
        args["topology"]["links"][0].update(kind="window", actors=[])
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "journey_no_door_path")
