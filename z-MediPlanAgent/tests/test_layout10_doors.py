from math import dist

import pytest
from shapely import Polygon, box

from tools.layout10.doors import conflicts, opening
from tools.layout10.walls import network, solids


@pytest.mark.parametrize(
    "a,b",
    [
        ([0, 0, 4, 4], [0, -3, 4, 0]),
        ([0, 0, 4, 4], [4, 0, 7, 4]),
        ([0, 0, 4, 4], [0, 4, 4, 7]),
        ([0, 0, 4, 4], [-3, 0, 0, 4]),
    ],
)
def test_hinges_faces_and_obstructions(a, b):
    rooms = [
        {"id": "r", "kind": "consultation", "group": "A", "box": a},
        {"id": "c", "kind": "corridor", "group": "B", "box": b},
    ]
    walls = network(rooms)
    (w,) = [v for v in walls if len(v["spaces"]) == 2]
    d = opening(w, ["r", "c"], "single", 0.4, 1.2, "all", "D")
    (leaf,) = d["leaves"]
    for pt in leaf["arc"]:
        assert dist(pt, leaf["hinge"]) == pytest.approx(1.1)
    sector = Polygon(leaf["sweep"])
    assert sector.area == pytest.approx(0.95, abs=0.002)
    assert box(*a).covers(sector)
    geom = solids(walls, [d])
    assert not conflicts([d], geom, [])
    assert conflicts([d], geom, [{"room_id": "r", "box": list(sector.bounds), "kind": "desk"}])
    assert conflicts([d, d | {"id": "other"}], geom, [])
