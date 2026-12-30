"""Domain support must distinguish a future room from an unfillable enclosed gap."""
import unittest

from agents.layout.layout_engine.domains import Choice
from agents.layout.layout_engine.propagation import unsupported_void


class RemainingAreas(unittest.TestCase):
    def test_enclosed_cells_can_still_receive_a_real_room_but_not_a_yard(self):
        ring = frozenset((x,y) for x in range(3) for y in range(3) if (x,y) != (1,1))
        placed = {"one": Choice(ring, frozenset(), None)}
        center = Choice(frozenset({(1,1)}), frozenset(), None)
        domain = ([center], set())
        self.assertFalse(unsupported_void(placed, set(), {"two": domain}, int))
        self.assertFalse(unsupported_void(placed, {(0,0)}, {(0,0): domain}, int))
        self.assertTrue(unsupported_void(placed, set(), {(0,0): domain}, int))

    def test_open_recess_remains_exterior(self):
        cells = frozenset({(0,0),(0,1),(0,2),(1,0),(1,2),(2,0),(2,2)})
        placed = {"one": Choice(cells, frozenset(), None)}
        self.assertFalse(unsupported_void(placed, set(), {}, int))
