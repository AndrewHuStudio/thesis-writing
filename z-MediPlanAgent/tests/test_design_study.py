import unittest
from ground_fixture import project, sample
from experiments.phase19.axis import solve
from layout_engine import Conflict
from experiments.circulation.analysis import measure


class FloorTest(unittest.TestCase):
    def test_same_commission(self):
        p, org = project(), sample()
        plan = solve(p, org)
        result = measure(p, org, plan)
        self.assertEqual(len(result["routes"]), 69)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["indoor"]["patient"]["count"], 6)
        self.assertIn("B2", {t["entry"] for t in result["routes"] if "R016" in t["stops"]})
        self.assertTrue(set(p["rooms"]) <= set(plan["boxes"]))
        plan["doors"] = []
        self.assertTrue(measure(p, org, plan)["errors"])

    def test_local_change_guards_every_other_group(self):
        from layout_engine.study import redesign_check, replace_group
        from layout_engine.validation import protected

        p, org = project(), sample()
        previous = solve(p, org)
        edit = replace_group(org, org["groups"][0], [["R029", "H049"]])
        revised = solve(p, edit, previous=previous, editable="0")
        self.assertTrue(redesign_check(p, previous, revised, "0"))
        self.assertEqual(protected(previous, "0"), protected(revised, "0"))
        with self.assertRaises(Conflict):
            replace_group(org, org["groups"][0], [["R029", "R002"]])

    def test_relabel_or_reverse_is_not_redesign(self):
        from layout_engine.study import replace_group
        from copy import deepcopy

        org = sample()
        old = org["groups"][1]
        replacement = deepcopy(old)
        replacement["hubs"][0]["name"] = "other"
        replacement["hubs"][0]["rooms"].reverse()
        with self.assertRaises(Conflict):
            replace_group(org, replacement, [["R033", "R032"], ["R031", "R032"]])

    def test_split_does_not_change_clinic_load(self):
        p, org = project(), sample()
        single = org | dict(entries={})
        baseline = measure(p, single, solve(p, single))
        split = measure(p, org, solve(p, org))
        self.assertEqual(len(baseline["routes"]), 69)
        for a, b in zip(baseline["routes"], split["routes"], strict=True):
            self.assertEqual(a["stops"], b["stops"])
            if "R016" in b["stops"] and b["role"] == "patient":
                self.assertEqual([a["entry"], b["entry"]], ["B1", "B2"])
