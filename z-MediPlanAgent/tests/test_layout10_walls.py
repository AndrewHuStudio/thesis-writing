"""Hand-measured partitions. Units are metres."""

import pytest
from shapely import union_all
from shapely.geometry import box, shape

from tools.layout10.walls import network, solids


def test_tee_coalesces_both_faces_and_cuts_only_the_door():
    rooms = [
        {"id": k, "box": b, "group": "g", "kind": "office"}
        for k, b in [("a", [0, 0, 4, 6]), ("b", [4, 0, 8, 3]), ("c", [4, 3, 8, 6])]
    ]
    walls = network(rooms)
    assert len(walls) == 10
    (host,) = [w for w in walls if set(w["spaces"]) == {"a", "b"}]
    assert host["axis"] == [[4, 0], [4, 3]]
    door = {"wall_id": host["id"], "segment": [[4, 1], [4, 2]]}
    mass = shape(solids(walls, [door]))
    assert mass.area == pytest.approx(8.32 * 6.32 - 3.84 * 5.84 - 2 * 3.84 * 2.84 - 0.16)
    assert mass.intersection(box(3.9, 1, 4.1, 2)).area == pytest.approx(0)
    assert mass.covers(box(3.92, 2.92, 4.08, 3.08))
    assert shape(solids(network(rooms, 0.2, 0.3), [])).area > mass.area


def test_reentrant_skin_cannot_extend_its_end_into_an_adjacent_room():
    rooms = [
        {"id": str(i), "group": "department", "box": b, "kind": "office"}
        for i, b in enumerate(([0, 0, 4, 8], [4, 4, 8, 8], [0, 8, 8, 12]))
    ]
    solid = shape(solids(network(rooms), []))
    expected = union_all([box(*r["box"]) for r in rooms]).buffer(0.16, join_style="mitre")
    for r in rooms:
        expected -= box(*r["box"]).buffer(-0.08)
    assert expected.symmetric_difference(solid).area < 1e-7
