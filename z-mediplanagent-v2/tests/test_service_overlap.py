"""Report rooms used by both flows. A shared room is not proof of a collision."""
import unittest

from graph.context import messages
from graph.state import initial
from services.geometry.service_access import assess
from test_layout_engine_constraints import chain
from test_service_access import publish, review


def supply():
    args = chain(3)
    for r in args["brief"]["rooms"]:
        r["access"] = r["access"] + ["clean", "dirty", "medicine"]
    for link in args["topology"]["links"]:
        link["actors"] = link["actors"] + ["clean", "dirty", "medicine"]
    args["topology"]["entrances"][1]["actors"].extend(["clean", "dirty", "medicine"])
    args["brief"]["journeys"] = [
        dict(id="supply", actor="clean", stops=["a", "c"]),
        dict(id="return", actor="dirty", stops=["c", "a"])]
    return args


class ServiceOverlap(unittest.TestCase):
    def test_inferred_intermediate_room_and_reverse_legs_visible_to_layout_and_lead(self):
        args = supply()
        note, artifact = publish(args)
        self.assertTrue(artifact, note)
        self.assertIn("shared_supply_waste", note)
        state = initial("核查回收", args["site"], [], "design") | args | dict(role="layout")
        self.assertIn("shared_supply_waste", messages(state)[1]["content"])
        report = review(args)
        self.assertTrue(report["ok"])
        self.assertIn("shared_supply_waste", report["pending"])
        issue = next(w for w in report["service_access"]["warnings"] if w["code"] == "shared_supply_waste")
        self.assertEqual(issue["rooms"], ["b"])
        self.assertEqual(issue["pairs"], [["a", "b"], ["b", "c"]])
        self.assertEqual(issue["journeys"], ["return", "supply"])

    def test_no_crossing_inferred_from_permission_or_shared_endpoint(self):
        args = supply()
        args["brief"]["journeys"][0]["stops"] = ["a", "b"]
        args["brief"]["journeys"][1]["stops"] = ["b", "c"]
        self.assertNotIn("shared_supply_waste", str(assess(args, args["topology"])))
        args["brief"]["journeys"][1].update(stops=["c", "a"])
        args["brief"]["journeys"][0].update(actor="medicine")
        issue = assess(args, args["topology"])
        self.assertIn("shared_supply_waste", str(issue))
        args["brief"]["journeys"].pop()
        self.assertNotIn("shared_supply_waste", str(assess(args, args["topology"])))

    def test_shared_route_origin_distinguishes_proposal_from_fixed_input(self):
        args = supply()
        def issue(state):
            return next(w for w in assess(state, state["topology"])["warnings"]
                        if w["code"] == "shared_supply_waste")
        self.assertEqual(issue(args)["sequence_source"], "brief")
        self.assertIn("Analyst", issue(args)["review"])
        self.assertEqual(issue(args | {"journeys": args["brief"]["journeys"]})["sequence_source"],
                         "commission")
        self.assertEqual(issue(args | {"journeys": []})["sequence_source"], "brief")

    def test_new_links_can_force_an_unlisted_return_despite_reachable_stops(self):
        args = supply()
        trip = dict(id="out", actor="dirty", stops=["b", "a", "c"])
        args["brief"]["journeys"] = [trip]
        report = assess(args, args["topology"])
        self.assertEqual(report["errors"], [])
        warning = next(w for w in report["warnings"] if w["code"] == "service_backtrack")
        self.assertEqual(warning["journey"], "out")
        self.assertEqual(warning["rooms"], ["b", "a", "b"])
        self.assertEqual(warning["sequence_source"], "brief")
        trip["stops"] = ["b", "a", "b", "c"]
        self.assertNotIn("service_backtrack", str(assess(args, args["topology"])))

    def test_a_planned_reversal_does_not_hide_an_extra_one_later(self):
        args = supply()
        args["brief"]["journeys"] = [dict(id="out", actor="dirty", stops=["b", "a", "b", "a", "c"])]
        report = assess(args, args["topology"])
        self.assertIn("service_backtrack", str(report["warnings"]))

    def test_assigned_entrance_and_via_are_part_of_a_planned_reversal(self):
        args = supply()
        args["brief"]["journeys"] = [dict(id="out", actor="dirty", stops=["b", "c"])]
        args["topology"]["journey_routes"] = [dict(journey="out", entrance="north", via=["a"])]
        report = assess(args, args["topology"])
        self.assertNotIn("service_backtrack", str(report["warnings"]))
