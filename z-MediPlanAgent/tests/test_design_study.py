import unittest
from experiments.phase19.commission import project
from layout_engine import solve, measure, Conflict


def sample():
    """Offline pressure test only. Online agents never receive this arrangement."""
    rooms = list(project()["rooms"])

    def hub(k, *ids):
        return dict(name=k, rooms=[rooms[i - 1] for i in ids])

    hubs = [
        [hub("收费厅", 27, 28, 29, 48, 49, 50)],
        [hub("取药区", 30, 31, 32, 33, 47, 43)],
        [hub("R001", 2, 3, 4, 5, 6, 7, 8, 9), hub("支持", 10, 11, 12, 13, 14)],
        [hub("R015", 16, 17, 18, 19, 20, 21), hub("辅助", 22, 23, 24, 25, 26)],
        [hub("采样厅", 36, 37, 38, 39, 40, 41, 42)],
        [hub("便民厅", 34, 35, 44, 45, 46, 51, 52)],
    ]
    return dict(
        groups=[dict(name=str(i), hubs=h) for i, h in enumerate(hubs)],
        direct=[["R031", "R032"], ["R032", "R033"], ["H040", "H041"]],
        main="B1",
        staff="B3",
        waste="B3",
        entries={"儿科": "B2"},
        first="0",
        near=[["0", "1"]],
    )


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
        from layout_engine.study import study, replace_group
        from layout_engine.review import protected

        p, org = project(), sample()
        previous = solve(p, org)
        edit = replace_group(org, org["groups"][0], [["R029", "H049"]])
        trial = study(p, edit, [{}], previous, "0")[0]
        self.assertEqual(trial["errors"], [])
        self.assertEqual(protected(previous, "0"), protected(trial["plan"], "0"))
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
