"""Offline proof scopes and alternative layout representations on synthetic commissions."""
from copy import deepcopy
import unittest

from agents.layout.layout_engine.study import explore
from services.geometry.verification import verify
from test_layout_partition import two_courts, ring_task
from test_layout_regions import problem_for, rect


class MeshProof(unittest.TestCase):
    def test_every_impossible_face_excludes_one_mesh_before_spending_the_search_budget(self):
        inputs = two_courts()
        for i in range(5):
            with self.subTest(room=i):
                result = explore(**inputs, method="adaptive", pitches=[(3000, 3000)], faces=[(0, 0, str(i))])
                m = result["measurements"]
                if i % 2 == 0:
                    self.assertEqual(result["status"], "feasible")
                    self.assertIn(str(i), m["partition"]["outdoor"][0]["faces_m"])
                else:
                    self.assertEqual(result["status"], "unknown")
                    self.assertEqual(result["candidates"], [])
                    proof = next(t["proof"] for t in m["trials"] if "proof" in t)
                    self.assertEqual(proof["scope"], "single_cell_mesh")
                    self.assertEqual(proof["code"], "contact_capacity")
                    self.assertIn((9, 8), [(s["required"], s["available"]) for s in proof["shortages"]])
                    self.assertLess(m["attempts"], 10)

    def test_odd_contact_cycle_does_not_exclude_multi_cell_polygons(self):
        p = problem_for("", count=4, minimum=9, maximum=27, size=12)
        p["site"]["column_grid"]["max_span"] = 9
        links = p["topology"]["links"]
        for a, b in (("0", "2"), ("0", "3"), ("1", "3")):
            links.append(dict(a=a, b=b, kind="wall", actors=[], reason="共墙"))
        result = explore(**p, method="auto")
        self.assertEqual(result["measurements"]["dispatch"], "non_rectangular_contacts")
        self.assertEqual(result["measurements"]["trials"][0]["proof"]["scope"], "single_cell_mesh")
        c, = result["candidates"]
        self.assertEqual(verify(**p, candidate=c), c["receipt"])
        self.assertEqual(len(result["measurements"]["shared_walls"]), 6)


def mixed_bays():
    p = problem_for("", count=2, size=12)
    for room, area in zip(p["brief"]["rooms"], (9.369, 12.018)):
        room.update(min_area=area, max_area=area, group="共享诊疗")
    p["site"]["buildable"] = rect(1.001, 1.001, 8.430, 4.301)
    return p


class VariableGeometry(unittest.TestCase):
    def test_variable_widths_are_solved_on_actual_millimetre_bounds(self):
        p = mixed_bays()
        before = deepcopy(p)
        result = explore(**p, method="adaptive")
        self.assertEqual(result["status"], "feasible", result["conflicts"])
        m = result["measurements"]
        self.assertEqual(m["strategy"], "variable")
        self.assertEqual(m["room_areas"], {"0": 9.369, "1": 12.018})
        c, = result["candidates"]
        self.assertEqual(verify(**p, candidate=c), c["receipt"])
        self.assertEqual(m["shared_walls"][0]["length"], 3)
        widths = []
        for room in c["geometry"]["rooms"]:
            xs = [round(x*1000) for x,y in room["polygon"]]
            widths.append(max(xs)-min(xs))
        self.assertEqual(widths, [3123, 4006])
        self.assertEqual(p, before)

    def test_no_survey_rounding_to_manufacture_space(self):
        p = mixed_bays()
        p["site"]["buildable"] = rect(1.001, 1.001, 8.4299, 4.301)
        r = explore(**p, method="adaptive")
        self.assertEqual((r["status"], r["candidates"]), ("unknown", []))

    def test_area_sufficient_but_implied_squares_do_not_fit_any_axis_aligned_mesh(self):
        p = problem_for("", count=6, minimum=9, maximum=9, size=12)
        p["site"]["buildable"] = rect(1,1,9.783,9.783)
        failed = explore(**p, method="auto")
        self.assertEqual(failed["status"], "unknown")
        self.assertEqual(failed["measurements"]["attempts"], 0)
        proof, = failed["conflicts"]
        self.assertEqual(proof["code"], "square_capacity")
        self.assertEqual((proof["required"], proof["available"]), (6,4))
        self.assertEqual(proof["scope"], "orthogonal_short_side")
        # Changing just the shape at the same nominal area permits two rows.
        p["site"]["buildable"] = rect(1,1,10.5,9.12)
        feasible = explore(**p, method="auto")
        self.assertEqual(feasible["status"], "feasible")
        self.assertEqual(len(feasible["candidates"][0]["geometry"]["rooms"]), 6)
        p["site"]["buildable"] = rect(1,1,9.783,9.783)
        for room in p["brief"]["rooms"]:
            room["max_area"] = 10
        control = explore(**p, method="auto", attempt_limit=8)
        self.assertNotEqual(control["conflicts"][0]["code"], "square_capacity")

    def test_continuous_wall_contact_can_move_off_a_regular_grid(self):
        p = two_courts()
        r = explore(**p, method="auto", faces=[(0,0,"3")])
        self.assertEqual(r["status"], "feasible")
        m = r["measurements"]
        self.assertEqual(m["strategy"], "variable")
        self.assertEqual(m["trials"][0]["proof"]["code"], "contact_capacity")
        self.assertGreater(m["partition"]["outdoor"][0]["longest_face_mm"]["3"],0)
        self.assertEqual(len(m["room_areas"]),13)
        self.assertEqual(verify(**p,candidate=r["candidates"][0]),r["candidates"][0]["receipt"])
