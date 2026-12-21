"""Compare the live solver with publicly archived, independently reviewed projects."""

import unittest

from experiments.phase19.replay import inputs, verify, refined, different
from experiments.phase19.axis import solve
from experiments.circulation.analysis import measure
from layout_engine.study import redesign_check


class Phase19Replay(unittest.TestCase):
    def test_online_decisions_and_current_approaches(self):
        cases = verify(inputs())
        self.assertEqual(list(cases), ["B07", "B08", "B10", "B08r2", "B08r3"])
        current = {}
        for label, v in cases.items():
            with self.subTest(label=label):
                p, o, x = v["problem"], v["intent"], v["record"]
                previous = current.get(x.get("base"))
                group = o["first"] if previous else None
                plan = solve(p, o, previous=previous, editable=group, **x["control"])
                current[label] = plan
                expected = refined(v)
                self.assertEqual(plan["exterior"], "wall_and_column_clearance")
                self.assertEqual(measure(p, o, plan)["plan_id"], expected["check"]["plan_id"])
                self.assertEqual(plan["doors"], expected["plan"]["doors"])
                conflicts = expected["check"]["issues"]["exterior_waste"]
                self.assertEqual(len(conflicts), {"B07": 0, "B10": 3}.get(label, 2))
                crossings = [i["with"] for i in conflicts if i["type"] == "crossing"]
                self.assertEqual(crossings, ["@main"] if label == "B10" else [])
                if previous:
                    self.assertEqual(redesign_check(p, previous, plan, group), x["moved"])
                    self.assertEqual(different(previous, plan, p["rooms"]), ["入口"])
                door = next(d for d in plan["doors"] if d["kind"] == "entry")
                door["path"] = [door["path"][0], door["point"]]
                self.assertIn("exterior clearance " + door["b"], measure(p, o, plan)["errors"])
                current[label] = expected["plan"]
