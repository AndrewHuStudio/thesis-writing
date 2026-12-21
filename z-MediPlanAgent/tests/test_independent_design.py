"""Public contract of the independent engine, tested with anonymous room ids."""

import unittest

from layout_engine import Conflict, pack


class TestPacking(unittest.TestCase):
    def setUp(self):
        self.rooms = {k: dict(area=16, short=3, cap=28) for k in "abcd"}
        self.design = dict(name="shared", hubs=[dict(name="desk", rooms=list("abcd"))])

    def test_required_direct_access_changes_actual_wall(self):
        for link in [("a", "b"), ("a", "c")]:
            result = pack(self.rooms, self.design, [link], 12)
            a, b = (result["boxes"][k] for k in link)
            self.assertEqual(a[1::2], b[1::2])
            self.assertIn(0, (a[2] - b[0], b[2] - a[0]))
            self.assertGreaterEqual((a[2] - a[0] - 0.2) * (a[3] - a[1] - 0.2), 16)

    def test_small_parcel_does_not_reduce_minimum_room_area(self):
        with self.assertRaises(Conflict):
            pack(self.rooms, self.design, [], 4)
