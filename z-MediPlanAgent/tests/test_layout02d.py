"""Tests for the offline spatial organization and post-layout probes."""
from itertools import combinations

import pytest
from shapely import LineString, box

pytest.importorskip("ortools")
from experiments.layout02d_partition import interfaces
from experiments.layout02d_use import dual_room, waiting_test


def test_shared_distributors_do_not_turn_a_single_transfer_room_into_a_pack():
    types = {"work": "corridor", "patients": "hall", "waste": "corridor", "store": "storage",
             "a": "consultation", "b": "treatment", "buffer": "waste_handling"}
    nodes = [{"id": key, "semantics": {"type": kind}} for key, kind in types.items()]
    pairs = [(k, peer) for k in ("a", "b") for peer in ("patients", "work")]
    pairs.extend([("work", "store"), ("buffer", "work"), ("waste", "buffer")])
    edges = [dict(from_id=a, to_id=b, kind="access") for a, b in pairs]
    edges.append(dict(from_id="store", to_id="patients", kind="adjacency"))
    topology = dict(instances=nodes, instance_plan=dict(relations=edges))
    graph, _, _, rear, front, packs = interfaces({"spatial_topology": topology})
    assert (rear, front) == ("work", "patients")
    assert packs == {"patients": ["a", "b"]}
    assert graph.has_edge("buffer", "waste")
    assert not graph.has_edge("patients", "store")


def example(w, h, rotated=False):
    def point(x, y):
        return [y, x] if rotated else [x, y]

    rooms = {"exam": box(*point(0, 0), *point(w, h)), "south": box(*point(0, -2), *point(w, 0)),
             "north": box(*point(0, h), *point(w, h + 2))}
    doors = [dict(id=k, from_id="exam", to_id=k, segment=[point(w/2-.6, y), point(w/2+.6, y)])
             for k, y in (("south", 0), ("north", h))]
    return rooms, doors


@pytest.mark.parametrize("rotated", [False, True])
def test_offset_keeps_zones_disjoint_and_openings_on_their_original_walls(rotated):
    rooms, doors = example(3, 5.5, rotated)
    poly = rooms["exam"]
    assert dual_room(poly, doors, rooms, "exam", False) is None
    result = dual_room(poly, doors, rooms, "exam", True)
    zones = [box(*result[k]) for k in ("bed", "desk", "lane")]
    assert all(poly.covers(s) for s in zones)
    assert all((a & b).area < 1e-8 for a, b in combinations(zones, 2))
    for door in doors:
        key = door["id"]
        segment = LineString(result["openings"][key])
        assert segment.length == pytest.approx(1.2)
        assert rooms[key].boundary.covers(segment)
        assert zones[2].boundary.covers(segment)
        door["segment"] = result["openings"][key]
    assert dual_room(poly, doors, rooms, "exam", False) == result


@pytest.mark.parametrize("w,h", [(2.5, 6.5), (4, 4)])
def test_area_alone_cannot_prove_fit(w, h):
    rooms, doors = example(w, h)
    assert not dual_room(rooms["exam"], doors, rooms, "exam", True)


def test_opposite_doors_need_usable_common_frontage():
    rooms, doors = example(3, 5.5)
    assert not dual_room(rooms["exam"], doors[:1], rooms, "exam", True)
    rooms.update(south=box(0, -2, 2.1, 0), north=box(.9, 5.5, 3, 7.5))
    assert not dual_room(rooms["exam"], doors, rooms, "exam", True)


def test_waiting_positions_avoid_patient_path_and_door():
    path, door = [[3, 0], [3, 4]], [[0, 0], [1.2, 0]]
    audit = {"circulation": [dict(kind="patient", parts=[dict(space_id="hall", points_m=path)])],
             "openings": [dict(from_id="hall", to_id=None, segment_m=door)]}
    outcome = waiting_test("hall", box(0, 0, 6, 4), audit)
    assert outcome["seats"]
    assert outcome["outside_band"] == pytest.approx(19.2)
    for seat in outcome["seats"]:
        assert LineString(path).distance(box(*seat)) >= .6 - 1e-7
        assert LineString(door).distance(box(*seat)) >= .9 - 1e-7
