"""Run after the revision using the local frozen snapshot."""

import unittest
from copy import deepcopy
from shapely import box

from check import check, shapes
from dimensions import review, net_spaces, clear_width
from redistribute import faces
from revision import approved, continuity, ACCEPTANCE
from scenario import OUT


class MeasuredPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.sig = approved(OUT)
        cls.data, _ = approved(ACCEPTANCE / "grid-revision-1227")
        cls.b = cls.data["brief"]
        cls.p = cls.data["plan"]
        cls.s = cls.data["design"]
        cls.hub, cls.hall, cls.team, cls.gallery = faces(cls.b)

    def test_no_change_to_brief(self):
        self.assertEqual(self.sig, self.data["reference"])
        self.assertEqual(self.b, self.source["brief"])
        self.assertEqual(self.p["plate"], self.source["plan"]["plate"])
        self.assertEqual(self.data["audit"]["patient_clinics"], 15)
        self.assertEqual(self.data["audit"]["unassigned"], 0)
        self.assertEqual(self.data["audit"]["overlap"], 0)

    def test_entry_is_measured_inside_a_bay(self):
        m = review(self.b, self.p, self.s)
        self.assertEqual(m, self.data["metrics"])
        self.assertGreater(m["main"], self.data["before"]["main"])
        a, y, c, v = m["apron"]
        self.assertTrue(net_spaces(self.p, self.s)[self.hall].buffer(1e-6).covers(box(a, y, c, v)))

    def test_wall_and_post_losses(self):
        plan = dict(parts={"r": [[0, 0, 20, 5]]}, grid=[[0, 10, 20], [0, 5]])
        net = net_spaces(plan, self.s)["r"]
        width, _ = clear_width(plan["parts"]["r"][0], net, self.s)
        self.assertAlmostEqual(width, 5 * self.s["metres_per_unit"] - self.s["post"])
        plan["grid"][0] = [0, 20]
        width, _ = clear_width(plan["parts"]["r"][0], net_spaces(plan, self.s)["r"], self.s)
        self.assertAlmostEqual(width, 5 * self.s["metres_per_unit"] - self.s["wall"])

    def test_frontages_and_indoor_access(self):
        new = self.data["metrics"]
        old = self.data["before"]
        self.assertLess(new["worst"], old["worst"])
        self.assertGreater(new["serve_faces"], old["serve_faces"])
        self.assertLess(new["walk_max"], old["walk_max"])
        self.assertEqual(len(new["inside"]), 15)
        self.assertGreater(min(new["widths"][self.hub]), min(old["widths"][self.hub]))
        self.assertTrue(all(continuity(self.b, self.p, self.s, new).values()))

    def test_collinear_exterior_rooms(self):
        polys = shapes(self.p)
        north = self.p["plate"][3]
        edge = [polys[k].bounds for k in self.b["graph"][self.gallery] if polys[k].bounds[3] == north]
        self.assertGreater(len(edge), 1)
        self.assertEqual(len({v[1] for v in edge}), 1)
        self.assertLess(polys[self.gallery].bounds[3], north)

    def test_opening_through_support_is_rejected(self):
        plan = deepcopy(self.p)
        main = next(d for d in plan["doors"] if d["mode"] == "main")
        main["point"][0] = min(plan["grid"][0], key=lambda v: abs(main["point"][0] - v))
        with self.assertRaisesRegex(AssertionError, "column at door"):
            check(self.b, plan, self.data["base"])


if __name__ == "__main__":
    unittest.main()
