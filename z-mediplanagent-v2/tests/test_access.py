"""Access is checked by actor on actual doors, separately from scripted journeys."""
from copy import deepcopy
import unittest

from services.geometry.access import check_access
from test_layout_engine import witness
from test_layout_engine_constraints import chain


class Access(unittest.TestCase):
    def setUp(self):
        self.candidate = witness(chain(4))
        self.rule = {"actor": "patient", "from": "a", "to": ["b", "d"], "entrance": "south"}

    def test_actual_door_path_and_no_mutation(self):
        candidate = deepcopy(self.candidate)
        result = check_access(candidate, [self.rule])
        self.assertEqual(candidate, self.candidate)
        self.assertTrue(result["ok"])
        self.assertFalse(result["failed"])
        self.assertEqual(len(result["passed"]), 2)
        self.assertEqual(result["paths"][1]["rooms"], ["a", "b", "c", "d"])
        self.assertEqual(result["paths"][1]["entrance"], "south")

    def test_avoid_transit_allows_target_but_no_crossing(self):
        result = check_access(self.candidate, [dict(self.rule, avoid_transit=["b"])])
        self.assertFalse(result["ok"])
        self.assertEqual([row["to"] for row in result["passed"]], ["b"])
        self.assertEqual([row["to"] for row in result["failed"]], ["d"])

    def test_entry_must_match_actor_and_arrival_room(self):
        for change in ({"from": "b"}, {"entrance": "north"}, {"actor": "staff"}):
            self.assertFalse(check_access(self.candidate, [self.rule | change])["ok"])
        staff = {"actor": "staff", "from": "b", "to": ["c"]}
        self.assertFalse(check_access(self.candidate, [staff])["ok"])
        plan = self.candidate["geometry"]
        for opening in plan["openings"]:
            opening.update(kind="controlled_door", actors=["staff"])
        self.assertTrue(check_access(self.candidate, [staff])["ok"])
        for entry in plan["entrances"]:
            entry["role"] = "exit"
        self.assertFalse(check_access(self.candidate, [staff])["ok"])

    def test_no_permission_from_a_window_or_another_actor(self):
        for change in ({"actors": ["staff"]}, {"kind": "window"}, {"kind": "wall"}):
            candidate = deepcopy(self.candidate)
            candidate["geometry"]["openings"][0].update(change)
            self.assertFalse(check_access(candidate, [self.rule])["ok"])

    def test_missing_data_cannot_pass(self):
        self.assertFalse(check_access({}, [self.rule])["ok"])
        for change in ({"to": []}, {"to": ["missing"]}, {"avoid_transit": ["missing"]},
                       {"to": "b"}, {"actor": "unknown"}, {"bypass": True}):
            self.assertFalse(check_access(self.candidate, [self.rule | change])["ok"])
