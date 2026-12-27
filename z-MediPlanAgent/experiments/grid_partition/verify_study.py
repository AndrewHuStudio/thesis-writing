"""Local acceptance checks. Run after the study, against one frozen output."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from check import check
from scenario import OUT
from extract import extract
from study import read


class FrozenStudy(unittest.TestCase):
    def setUp(self):
        self.path = OUT / "locked.json"
        data = read(self.path)
        self.brief = data["brief"]
        self.plan = data["plan"]
        self.base = data["base"]
        self.audit = data["audit"]

    def verify(self):
        return check(self.brief, self.plan, self.base)

    def test_round_trip(self):
        digest = read(OUT / "lock-digest.json")
        self.assertEqual(sha256(self.path.read_bytes()).hexdigest(), digest["sha256"])
        self.assertEqual(self.verify(), self.audit)
        self.assertEqual(len(self.brief["rooms"]), 40)
        self.assertEqual(self.audit["patient_clinics"], 15)
        self.assertEqual(self.audit["pending"], 5)
        self.assertGreater(self.audit["moved_axes"], 0)
        self.assertTrue(any(self.audit["zone_change"].values()))
        self.assertTrue(any(len(r) > 1 for r in self.plan["parts"].values()))

    def test_schedule_contains_no_location_or_door(self):
        # A reduced input with no coordinate, adjacency or opening fields must
        # suffice. Reverse its order and vary forbidden information independently.
        schedule = self.brief["rooms"]
        rows = []
        for r in schedule.values():
            raw = dict(name=r["name"], type=r["kind"], level=r["level"])
            rows.append(
                dict(baseline_semantics={"raw": raw}, geometry=dict(polygon_area_share_of_sum=r["share"]))
            )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "mock.json"
            for extra in (False, True):
                if extra:
                    rows.reverse()
                    for n, row in enumerate(rows):
                        row.update(spatial_id=n, door_ids=[n + 1])
                        row["geometry"]["polygon"] = [[n, -n]]
                mock = dict(rooms=rows, floor=dict(metric_scale=None), partition="mock", sample_id="mock")
                source.write_text(json.dumps(mock), encoding="utf8")
                extract(source, root)
                self.assertEqual(read(root / "program.json"), schedule)

    def test_unknowns_have_no_confirmed_access(self):
        pending = {k for k, v in self.brief["rooms"].items() if v["kind"] == "unknown"}
        modes = Counter(d["mode"] for d in self.plan["doors"] if d["b"] in pending)
        self.assertEqual(modes, {"pending": 5})

    def test_window_is_not_a_passage(self):
        next(d for d in self.plan["doors"] if d["mode"] == "counter")["mode"] = "patient"
        with self.assertRaisesRegex(AssertionError, "openings"):
            self.verify()

    def test_lost_staff_connection(self):
        d = next(d for d in self.plan["doors"] if d["mode"] == "controlled")
        self.plan["doors"].remove(d)
        with self.assertRaisesRegex(AssertionError, "openings"):
            self.verify()

    def test_column_in_clinic(self):
        k = next(k for k, v in self.brief["rooms"].items() if v["kind"] == "consultation")
        x, y, u, v = self.plan["parts"][k][0]
        for grid, m in zip(self.plan["grid"], [(x + u) / 2, (y + v) / 2]):
            if m not in grid:
                grid.append(m)
                grid.sort()
        with self.assertRaisesRegex(AssertionError, "post inside"):
            self.verify()

    def test_overlap(self):
        cells = next(iter(self.plan["parts"].values()))
        cells.append(deepcopy(cells[0]))
        with self.assertRaisesRegex(AssertionError, "overlap"):
            self.verify()

    def test_unassigned_area(self):
        cell = next(r[0] for r in self.plan["parts"].values() if len(r) == 1 and r[0][1] == 0)
        cell[1] += 0.1
        with self.assertRaisesRegex(AssertionError, "unassigned"):
            self.verify()

    def test_undeclared_exterior(self):
        self.plan["exterior"] = [[0, 0, 1, 1]]
        with self.assertRaisesRegex(AssertionError, "site"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
