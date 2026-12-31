"""Site-coordinate regressions. The sample supplies only its boundary and connections."""
from copy import deepcopy
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from itertools import pairwise
import json
from pathlib import Path
import unittest

from agents.layout import layout_engine
from services.geometry.verification import verify
from services.geometry.geometry import contains, corners, inside, twice_area
from services.geometry.inputs import read
from test_layout_engine import data, witness
from test_layout_engine_constraints import resign


SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "commission_five_specialties.json"
EXPECTED = "8e64f734a3ffb81091c7004cf39e4aea46bcaf967cc10c68f4f9465f81855891"


def probe(site):
    """One abstract cell to exercise all site approaches. No clinical program or journey."""
    roles = [entry["role"] for entry in site["entrances"]]
    room = dict(id="cell", name="unit", department="test", function="geometry",
                min_area=25, max_area=36, access=roles)
    entries = [dict(id=e["id"], room="cell", actors=[e["role"]]) for e in site["entrances"]]
    return dict(site=site, brief=dict(rooms=[room], journeys=[]),
                topology=dict(links=[], entrances=entries))


class Survey(unittest.TestCase):
    def setUp(self):
        raw = SAMPLE.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), EXPECTED)
        self.site = json.loads(raw)["project"]["layout_site"]

    def test_original_precision_connections_and_digest_survive_replay(self):
        args = probe(self.site)
        before = deepcopy(args)
        problem = read(**args)
        for key in ("redline", "buildable"):
            ring = getattr(problem, key)
            self.assertEqual(len(ring), 6)
            self.assertEqual(ring, tuple(tuple(Fraction(str(v)) * 1000 for v in p)
                                         for p in self.site[key][:-1]))
            self.assertEqual(len(self.site[key]), 7)
        self.assertEqual(abs(twice_area(problem.redline)), 8594 * 2_000_000)
        self.assertEqual(abs(twice_area(problem.buildable)) / 2_000_000,
                         Fraction("6282.9232728193035384899916869956"))
        candidate = witness(args)
        encoded = json.dumps(before, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(candidate["receipt"]["input_digest"], sha256(encoded.encode()).hexdigest())
        self.assertIn("journey_sequences", candidate["receipt"]["pending"])
        doors = candidate["geometry"]["entrances"]
        self.assertEqual(len(doors), 4)
        by_id = {e["id"]: e for e in self.site["entrances"]}
        self.assertEqual(set(by_id), {d["id"] for d in doors})
        for door in doors:
            source = by_id[door["id"]]
            self.assertEqual(door["actors"], [source["role"]])
            self.assertNotIn(source["point"], door["segment"])
            for p in door["segment"]:
                self.assertTrue(inside(problem.buildable, tuple(Fraction(str(v)) * 1000 for v in p)))
        self.assertEqual(args, before)
        self.assertEqual(sha256(SAMPLE.read_bytes()).hexdigest(), EXPECTED)

    def test_open_closed_reversed_retain_distinct_input_identities(self):
        original = probe(self.site)
        base = witness(original)
        identities = {base["receipt"]["input_digest"]}
        for mode in ("open", "reversed", "reversed_open"):
            args = deepcopy(original)
            for key in ("redline", "buildable"):
                points = args["site"][key]
                if "reversed" in mode:
                    points.reverse()
                if "open" in mode:
                    points.pop()
            c = witness(args)
            self.assertEqual(c["geometry"], base["geometry"])
            identities.add(c["receipt"]["input_digest"])
            with self.assertRaises(ValueError):
                verify(candidate=base, **args)
        self.assertEqual(len(identities), 4)

    def test_rounded_vertex_would_cross_two_original_setbacks(self):
        survey = json.loads(SAMPLE.read_bytes(), parse_float=Decimal, parse_int=Decimal)["project"]["layout_site"]
        setbacks = (6, 6, 6, 5, 5, 11)
        with localcontext() as context:
            context.prec = 50
            deficits = []
            for i, ((x, y), (u, v)) in enumerate(pairwise(survey["redline"])):
                dx, dy = u - x, v - y
                length = (dx * dx + dy * dy).sqrt()

                def deficit(points):
                    clearance = min(((b - y) * dx - (a - x) * dy) / length for a, b in points)
                    return (setbacks[i] - clearance) * 1000

                self.assertLess(abs(deficit(survey["buildable"])), Decimal("2e-11"))
                deficits.append(deficit([(round(a, 3), round(b, 3)) for a, b in survey["buildable"]]))
            self.assertAlmostEqual(float(deficits[2]), 0.545578066084, places=9)
            self.assertAlmostEqual(float(deficits[3]), 0.644744510725, places=9)
        ring = read(**probe(self.site)).buildable
        self.assertTrue(inside(ring, ring[3]))
        self.assertFalse(inside(ring, (92318, 70579)))

    def test_grid_checks_agree_with_fractional_polygon_at_each_survey_edge(self):
        for reverse in (False, True):
            if reverse:
                self.site["buildable"].reverse()
            problem = read(**probe(self.site))
            ring = problem.buildable
            for a, b in pairwise((*ring, ring[0])):
                for ref in (a, tuple(Fraction(x + y, 2) for x, y in zip(a, b))):
                    for offset in (-1, 0, 1):
                        x, y = (round(v) + offset for v in ref)
                        for dx in (-300, 300):
                            for dy in (-300, 300):
                                box = min(x, x + dx), min(y, y + dy), max(x, x + dx), max(y, y + dy)
                                expected = contains(ring, corners(box))
                                self.assertEqual(problem.covers_box(box), expected, (reverse, box))
        self.assertFalse(problem.covers_box((92018, 70279, 92318, 70579)))
        self.assertTrue(problem.covers_box((92017, 70278, 92317, 70578)))

    def test_repeated_or_crossing_ring_rejected_with_optional_tail(self):
        for ring in (
            [[5, 6], [54, 6], [5, 6], [54, 43], [5, 43]],
            [[5, 6], [54, 6], [54, 43], [5, 43], [5, 6], [5, 6]],
            [[5, 6], [54, 43], [5, 30], [54, 6], [5, 6]],
            [[5, 6], [54, 6], [5, 6]],
            [[5, 6], [60.0001, 6], [54, 43], [5, 43]],
        ):
            with self.subTest(ring=ring):
                args = data()
                args["site"]["buildable"] = ring
                self.assertEqual(layout_engine.solve(**args)["status"], "invalid")

    def test_post_touching_boundary_accepted_but_point_one_mm_over_rejected(self):
        args = data()
        candidate = witness(args)
        grid = candidate["geometry"]["column_grid"]
        east_mm = max(round(x * 1000) for x, _ in grid["columns"]) + round(grid["column_size"] * 500)
        for gap in (0, 1, -1):
            east = (10 * east_mm + gap) / 10_000
            args["site"]["buildable"] = [[5, 6], [east, 6], [east, 43], [5, 43]]
            resign(candidate, args)
            if gap < 0:
                with self.assertRaisesRegex(ValueError, "column_grid"):
                    verify(candidate=candidate, **args)
            else:
                self.assertEqual(verify(candidate=candidate, **args), candidate["receipt"])
            fresh = witness(args)
            right = max(x for x, _ in fresh["geometry"]["column_grid"]["columns"])
            self.assertLessEqual(round(right * 1000) + 150, Fraction(str(east)) * 1000)

    def test_fine_connection_retains_precision_while_door_stays_on_grid(self):
        args = data()
        args["site"]["buildable"][0][0] = 5.0001
        args["site"]["entrances"][0]["point"] = [29.5004, 0]
        self.assertEqual(read(**args).entries[0]["source"][0], Fraction("29500.4"))
        door = witness(args)["geometry"]["entrances"][0]
        for p in door["segment"]:
            self.assertTrue(all((Fraction(str(v)) * 1000).denominator == 1 for v in p))
        args["site"]["entrances"][0]["point"] = [29.5004, -0.0001]
        self.assertEqual(layout_engine.solve(**args)["status"], "invalid")
