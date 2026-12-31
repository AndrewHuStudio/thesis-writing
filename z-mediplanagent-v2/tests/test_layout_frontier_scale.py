"""Exact-area stress inputs. Test supplies an empty site and a contact graph only."""
from math import sqrt
import unittest

from agents.layout.layout_engine.study import explore
from services.geometry.verification import verify
from test_layout_regions import problem_for, rect


def mixed(n):
    p = problem_for("", count=n, size=16)
    span = sqrt(10.6935*n/.5)
    w, h = round(span*sqrt(2), 3), round(span/sqrt(2), 3)
    p["site"].update(redline=rect(0, 0, round(w+4, 3), round(h+4, 3)),
                     buildable=rect(2, 2, round(w+2, 3), round(h+2, 3)))
    p["site"]["entrances"][0]["point"] = [round(w/2+2, 3), 0]
    for i, room in enumerate(p["brief"]["rooms"]):
        value = (9.369, 12.018)[i % 2]
        room.update(min_area=value, max_area=value)
    return p


class MixedWidths(unittest.TestCase):
    def test_medium_partition_reaches_every_room_without_contact_fallback(self):
        inputs = mixed(82)
        report = explore(**inputs, method="adaptive", attempt_limit=240)
        m = report["measurements"]
        self.assertEqual(report["status"], "feasible", (m["deepest_placed"], report["conflicts"]))
        self.assertEqual(m["strategy"], "variable")
        self.assertEqual(m["journey_paths"]["visit"], [str(i) for i in range(82)])
        self.assertEqual(m["room_areas"], {r["id"]: r["min_area"] for r in inputs["brief"]["rooms"]})
        c, = report["candidates"]
        self.assertEqual(verify(**inputs, candidate=c), c["receipt"])

    def test_a_new_column_conflict_preserves_the_parent_branch(self):
        from agents.layout.layout_engine.local_fabric import extend
        from services.geometry.inputs import read
        from services.geometry.regions import Region
        p = problem_for("", count=3, size=12)
        p["site"]["entrances"][0]["point"] = [4,0]
        p["topology"]["links"][1].update(kind="wall", actors=[])
        problem = read(**p)
        rooms = {}
        state = None
        for key, box in [("0", (3,3,5,5)), ("1", (3,5,5,7))]:
            rooms[key] = Region.parse(rect(*box))
            state, issue = extend(problem, rooms, state, key)
            self.assertIsNone(issue)
        # A new permanent corner inside the old column's protection zone.
        rooms["2"] = Region.parse(rect(5,5.15,7,7))
        _, issue = extend(problem, rooms, state, "2")
        self.assertEqual(issue, "column_grid")
        rooms["2"] = Region.parse(rect(5,5,7,7))
        _, issue = extend(problem, rooms, state, "2")
        self.assertIsNone(issue)

    def test_area_capacity_catches_a_shared_bottleneck(self):
        from agents.layout.layout_engine.propagation import capacity_shortage
        from agents.layout.layout_engine.domains import Choice
        from services.geometry.regions import Region
        cell = Choice(frozenset({(0,0)}),frozenset(),Region.parse(rect(0,0,3.123,3)))
        remaining = {k: ([cell],set()) for k in ("0","2")}
        self.assertEqual(set(capacity_shortage(remaining)), {"0","2"})
        other = Choice(frozenset({(0,1)}),frozenset(),Region.parse(rect(0,3,3.123,6)))
        remaining["2"] = ([cell,other],set())
        self.assertFalse(capacity_shortage(remaining))
