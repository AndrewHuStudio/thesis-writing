"""Offline validation of source extraction, service scope and non-passage semantics."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import brief_graph as bg


def actions(graph, action):
    return [r for r in graph["relations"] if r["action"] == action]


class TestBriefGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.teaching = bg.teaching_graph()
        cls.campus = bg.campus_graph()

    def test_sources_and_roles(self):
        g = self.teaching
        prior = bg.read(bg.OLD / "brief.json")["spaces"]
        self.assertEqual([{k: r[k] for k in prior[0]} for r in g["rooms"]], prior)
        self.assertEqual(85, g["source"]["schedule_rows"])
        self.assertEqual("controlled_work", bg.validate(g)["brief:I08:1"]["role"])
        for candidate, n in ((g, 116), (self.campus, 290)):
            self.assertEqual(n, len(bg.validate(candidate)))
            self.assertFalse(candidate["paired_as_built"])
            unknown = [r for r in candidate["rooms"] if r["role"] is None]
            self.assertTrue(unknown)
            self.assertTrue(all(r["role_status"] == "unknown" for r in unknown))
            self.assertTrue(all(not r["service_users"] for r in candidate["rooms"]
                                if r["users_status"] == "unknown"))
            self.assertTrue(all(not set(r) & {"geometry", "zone", "access", "door", "positive_pairs"}
                                for r in candidate["rooms"]))

    def test_door_window_and_route(self):
        g = self.teaching
        door, = actions(g, "staff_door_on_common_wall")
        self.assertEqual((2, 2), (len(door["from_ids"]), len(door["to_ids"])))
        self.assertEqual({"unit": "minimum_pairs", "count": 1}, door["demand"])
        self.assertEqual("staff", door["controlled_for"])
        window, = actions(g, "specimen_window")
        self.assertFalse(window["pedestrian"])
        self.assertEqual(["brief:L03:1"], window["to_ids"])
        connection, = actions(g, "stretcher_route")
        avoid, = actions(g, "route_exclusion")
        self.assertEqual(["brief:I06:1"], avoid["avoid_ids"])
        self.assertEqual("互斥", avoid["priority"])
        self.assertEqual(connection["from_ids"], avoid["from_ids"])
        self.assertEqual(connection["to_ids"], avoid["to_ids"])
        self.assertEqual("必需", connection["priority"])

    def test_routes_and_abstract_interfaces(self):
        teaching = self.teaching
        route, = actions(teaching, "same_clinic_return")
        self.assertEqual(12, len(route["from_ids"]))
        self.assertEqual(["brief:L02:1"], route["to_ids"])
        self.assertEqual(["from", "to", "from"], route["ordered_stops"])
        self.assertEqual([[0, 2]], route["same_instance"])
        payment, = actions(teaching, "payment_then_dispensing")
        self.assertEqual(route["id"], payment["after"])
        self.assertEqual(["brief:P02:1"], payment["from_ids"])
        self.assertEqual(["brief:D03:1"], payment["to_ids"])
        visit, = actions(teaching, "visitor_route")
        self.assertEqual("consultation_area", visit["avoid_scope"])
        self.assertEqual("inpatient_lift_lobby", visit["to_external"])
        transfer, = actions(teaching, "bed_lift_transfer")
        self.assertEqual("bed_capable_lift", transfer["to_external"])
        self.assertEqual(["inpatient", "surgery"], transfer["transfer_scope"])
        supply, = actions(teaching, "clean_supply")
        recovery, = actions(teaching, "used_goods_return")
        self.assertEqual(["to", "from"], recovery["ordered_stops"])
        for r in (supply, recovery):
            self.assertTrue(r["document_shared_segments"])
            self.assertEqual("proposal", r["endpoint_status"])
        for r in (visit, transfer, supply, recovery):
            self.assertFalse(r["to_ids"])
            self.assertNotIn(r["to_external"], bg.validate(teaching))

    def test_diagnostic_index_alignment(self):
        r, = actions(self.campus, "shared_diagnostics")
        rooms = bg.validate(self.campus)
        self.assertEqual("proposal", r["endpoint_status"])
        self.assertIn("N", r["client_groups"])
        for side, field in (("from_ids", "client_groups"), ("to_ids", "provider_groups")):
            self.assertEqual(set(r[field]), {rooms[i]["group_id"] for i in r[side]})
        bad = deepcopy(self.campus)
        record, = actions(bad, "shared_diagnostics")
        record["from_ids"] = [i for i in record["from_ids"] if rooms[i]["group_id"] != "N"]
        with self.assertRaisesRegex(ValueError, "client_groups"):
            bg.validate(bad)

    def test_invalid_claims_fail_closed(self):
        for op, key, invalid in (
            ("specimen_window", "pedestrian", True),
            ("staff_team", "priority", "必需"),
            ("staff_door_on_common_wall", "to_ids", ["brief:M06:1"]),
            ("route_exclusion", "avoid_ids", []),
            ("membership", "from_ids", ["unknown"]),
            ("same_clinic_return", "same_instance", []),
            ("bed_lift_transfer", "to_ids", ["brief:P01:1"]),
        ):
            with self.subTest(action=op):
                changed = deepcopy(self.teaching)
                actions(changed, op)[0][key] = invalid
                with self.assertRaises(ValueError):
                    bg.validate(changed)

    def test_no_number_preference(self):
        # Exchange the script's representative for a different internal-medicine room.
        schedule, groups, trips, origin = bg.campus_evidence()
        for task in trips:
            task["stops"] = ["B11" if i == "B02" else i for i in task["stops"]]
        with patch.object(bg, "campus_evidence", return_value=(schedule, groups, trips, origin)):
            self.assertEqual(self.campus, bg.campus_graph())
        routes = actions(self.campus, "scenario_route")
        self.assertEqual({f"T{i:02}" for i in range(1, 26)}, {s for r in routes for s in r["source"]})
        self.assertTrue(all(r["status"] == "proposal" for r in routes))

    def test_partitions(self):
        for g, before, after in ((self.teaching, 65, 52), (self.campus, 180, 180)):
            data = bg.audit(g)
            self.assertEqual(before, data["partitions"]["purpose"]["exchangeable_rooms"])
            self.assertEqual(after, data["partitions"]["full"]["exchangeable_rooms"])
            self.assertEqual(data["partitions"]["purpose_department"], data["partitions"]["full"])
            changed = deepcopy(g)
            changed["rooms"].reverse()
            changed["relations"].reverse()
            self.assertEqual(data["partitions"], bg.audit(changed)["partitions"])

    def test_scope_counts(self):
        a, b = (bg.scope_probe(g) for g in (self.teaching, self.campus))
        self.assertEqual((40, 24), (a["role_options"], a["scope_options"]))
        self.assertEqual((4094, 52), (a["labeled_assignments"], a["type_partitions"]))
        self.assertEqual(4, a["staff_door_options"])
        self.assertEqual((225, 40), (b["role_options"], b["scope_options"]))
        self.assertEqual(200, b["within_target_options"])
        self.assertEqual("proposal", b["status"])

    def test_frozen_input_mismatch(self):
        with patch.object(bg, "L_SHA", "broken"):
            with self.assertRaisesRegex(ValueError, "digest"):
                bg.campus_graph()


if __name__ == "__main__":
    unittest.main()
