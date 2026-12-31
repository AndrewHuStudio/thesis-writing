"""Offline geometric contracts use small inputs and the V2 commission site."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from agents.layout import layout_engine
from services.geometry.verification import verify


def data():
    source = Path(__file__).resolve().parents[1] / "examples" / "commission.json"
    site = json.loads(source.read_text(encoding="utf-8"))["project"]["layout_site"]
    rooms = [
        dict(id=rid, name=rid, department="unit", function="test",
             min_area=12, max_area=16, access=["patient", "staff"])
        for rid in ("a", "b")
    ]
    brief = dict(rooms=rooms, journeys=[dict(id="out", actor="patient", stops=["a", "b"])])
    link = dict(a="a", b="b", kind="door", actors=["patient"], reason="visit")
    topology = dict(links=[link], entrances=[
        dict(id="south", room="a", actors=["patient"]),
        dict(id="north", room="b", actors=["staff"]),
    ])
    return dict(site=site, brief=brief, topology=topology)


def witness(inputs):
    result = layout_engine.solve(**inputs)
    if result["status"] != "feasible":
        raise AssertionError(result)
    candidate = result["candidates"][0]
    restored = json.loads(json.dumps(candidate))
    receipt = verify(candidate=restored, **inputs)
    if not receipt["checks"] or not all(receipt["checks"].values()):
        raise AssertionError(receipt)
    if receipt != candidate["receipt"]:
        raise AssertionError((receipt, candidate["receipt"]))
    return candidate


class GeometryContract(unittest.TestCase):
    def test_declared_min_side_changes_geometry_and_rejects_old_candidate(self):
        args = data()
        prior = witness(args)
        args["brief"]["rooms"][0]["min_side"] = 4
        with self.assertRaises(ValueError):
            verify(candidate=prior, **args)
        current = witness(args)
        by_id = {r["id"]: r["bounds"] for r in current["geometry"]["rooms"]}
        x, y, right, top = by_id["a"]
        self.assertAlmostEqual(right - x, 4)
        self.assertAlmostEqual(top - y, 4)
        args["brief"]["rooms"][0]["min_side"] = 4.001
        result = layout_engine.solve(**args)
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["status"], "unknown")

    def test_real_doors_two_site_connections_and_repeatability(self):
        args = data()
        original = deepcopy(args)
        candidate = witness(args)
        self.assertEqual(args, original)
        self.assertEqual(candidate, witness(args))
        g = candidate["geometry"]
        self.assertEqual({r["id"] for r in g["rooms"]}, {"a", "b"})
        self.assertEqual(len(g["openings"]), 1)
        self.assertEqual(g["openings"][0]["kind"], "door")
        self.assertEqual(len(g["entrances"]), 2)
        for entry in g["entrances"]:
            for x, y in entry["segment"]:
                self.assertTrue(5 <= x <= 54 and 6 <= y <= 43)
        self.assertEqual(candidate["receipt"]["candidate_id"], candidate["id"])
        self.assertIn("column_grid", candidate["receipt"]["checks"])
        self.assertTrue(candidate["receipt"]["pending"])

    def test_window_wall_and_restricted_door_cannot_transport_patient(self):
        for kind, actors in (("window", []), ("wall", []), ("controlled_door", ["staff"])):
            with self.subTest(kind=kind):
                args = data()
                args["topology"]["links"][0].update(kind=kind, actors=actors)
                result = layout_engine.solve(**args)
                self.assertEqual(result["status"], "infeasible")
                self.assertEqual(result["candidates"], [])
                self.assertIn("out", str(result["conflicts"]))

    def test_receipt_cannot_move_to_different_version_or_geometry(self):
        args = data()
        candidate = witness(args)
        for field in args:
            other = deepcopy(args)
            other[field]["version"] = 2
            with self.assertRaises(ValueError):
                verify(candidate=candidate, **other)
        for field in ("id", "geometry", "receipt"):
            changed = deepcopy(candidate)
            if field == "id":
                changed[field] += "x"
            elif field == "geometry":
                changed[field]["openings"][0]["kind"] = "window"
            else:
                changed[field]["checks"]["openings"] = 1
            with self.assertRaises(ValueError):
                verify(candidate=changed, **args)

    def test_exact_area_bound_and_missing_station(self):
        args = data()
        args["brief"]["rooms"][0].update(min_area=2000, max_area=2001)
        result = layout_engine.solve(**args)
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["measurements"]["buildable_area"], 49 * 37)
        args = data()
        args["brief"]["journeys"][0]["stops"][1] = "missing"
        self.assertEqual(layout_engine.solve(**args)["status"], "invalid")
