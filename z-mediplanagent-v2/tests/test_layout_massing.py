"""Floor envelopes on independently varied, nonuniform bay grids."""
import unittest
from itertools import accumulate, product

from agents.layout.layout_engine.domains import perimeter
from agents.layout.layout_engine.field_mesh import connected, shape


def boxes_for(widths, heights):
    xs = list(accumulate(widths, initial=0))
    ys = list(accumulate(heights, initial=0))
    return {(i, j): (xs[i], ys[j], xs[i + 1], ys[j + 1])
            for i, j in product(range(len(widths)), range(len(heights)))}


def walls(body, boxes):
    ring = perimeter(body, boxes.__getitem__)
    if not ring:
        raise AssertionError("Disconnected or perforated envelope")
    return sorted(round(1000 * (abs(x - a) + abs(y - b)))
                  for (x, y), (a, b) in zip(ring, ring[1:] + ring[:1]))


class Massing(unittest.TestCase):
    def test_floor_has_longer_forefronts_with_same_number_of_cells(self):
        from agents.layout.layout_engine.massing import compose

        boxes = boxes_for([1700, 2000, 1900] * 20, [1800, 2100] * 23)
        domain = {p for p in boxes if p[0] >= 17 or p[1] >= 15}
        count = 1625
        signatures = set()
        original = walls(shape(domain, count, 0), boxes)
        for phase in range(4):
            with self.subTest(phase=phase):
                body = compose(domain, boxes, count, phase, ())
                self.assertEqual(len(body), count)
                self.assertTrue(body <= domain)
                self.assertTrue(connected(body))
                edges = walls(body, boxes)
                self.assertLess(len(edges), len(original))
                self.assertGreater(max(edges), max(original))
                signatures.add(tuple(edges))
                self.assertEqual(compose(frozenset(domain), boxes, count, phase, ()), body)
        self.assertGreaterEqual(len(signatures), 3)

    def test_different_road_frontages_shift_envelope_without_scoring_outside_length(self):
        from agents.layout.layout_engine.massing import compose

        boxes = boxes_for([1700, 2000] * 16, [1900] * 25)
        domain = set(boxes)
        def proposal(x, y):
            return compose(domain, boxes, 215, 1, ((x, y),))

        left, right = proposal(850, -500), proposal(58200, -500)
        self.assertNotEqual(left, right)
        self.assertEqual(left, proposal(850, -50000))
        self.assertTrue(any(i == 0 for i, j in left))
        self.assertTrue(any(i == 31 for i, j in right))

    def test_uses_real_axis_coordinates_for_road_projection(self):
        from agents.layout.layout_engine.massing import compose

        boxes = boxes_for([1800] * 24 + [4400] * 12, [2100] * 31)
        domain = set(boxes)
        source = (73000, -1000)
        body = compose(domain, boxes, 230, 2, (source,))
        self.assertTrue(any(boxes[p][0] < source[0] < boxes[p][2] for p in body))

    def test_rejects_perforated_site_and_insufficient_connected_capacity(self):
        from agents.layout.layout_engine.massing import compose

        boxes = boxes_for([1900] * 7, [1900] * 5)
        hole = set(boxes) - {(3, 2)}
        split = {p for p in boxes if p[0] != 3}
        for domain, n in ((hole, 34), (split, 16), (split, 31), (split, 0)):
            with self.subTest(n=n), self.assertRaises(ValueError):
                compose(domain, boxes, n, 0, ())
