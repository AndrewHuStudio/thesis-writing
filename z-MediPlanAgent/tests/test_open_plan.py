import unittest
from test_design_study import sample, project
from layout_engine import solve, measure


class OpenPlan(unittest.TestCase):
    def test_shared_access_is_possible(self):
        p = project()
        o = sample() | dict(entries={}, secondary=[])
        f = solve(p, o, order=["0", "1", "4", "2", "3", "5"], breadth=43, link=2.8)
        self.assertFalse(set(f["boxes"]) & {"$vest", "$street", "$back"})
        for k, r in p["rooms"].items():
            if r["kind"] == "consultation":
                self.assertEqual(sum(k in (d["a"], d["b"]) for d in f["doors"]), 1)
        c = measure(p, o, f)
        self.assertFalse(c["errors"], c["errors"])
        self.assertEqual(len(c["routes"]), 69)
        self.assertEqual(len(c["routes"][0]["points"]) > 1, True)
        f["doors"] = [d for d in f["doors"] if "R002" not in (d["a"], d["b"])]
        self.assertTrue(measure(p, o, f)["errors"])
