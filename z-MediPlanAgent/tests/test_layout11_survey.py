"""The survey counts documented movement, not inferred passage through a wall."""

import networkx as nx

from experiments.layout11.survey_access import network


def test_waiting_routes_end_at_the_first_consultation_and_unknown_pairs_stay_unknown():
    types = {
        "a": "hall",
        "b": "corridor",
        "c": "corridor",
        "d": "vestibule",
        "x": "consultation",
        "y": "consultation",
        "z": "consultation",
    }
    graph = nx.Graph([("a", "b"), ("b", "c"), ("c", "a"), ("b", "d"), ("c", "x"), ("a", "y"), ("y", "z")])
    values = network(graph, types, {"x", "y", "z"}, {"a"})
    assert values["independent_cycles"] == 1
    assert values["branches"] == 1
    assert values["waiting_hops"] == {"x": 2, "y": 1, "z": None}
    assert values["max_served"] == 1
    assert values["room_room_edges"] == 1
    assert values["consultation_modes"]["z"] == ["room"]
    assert values["axis"]["path"] in (["a", "b", "d"], ["c", "b", "d"])
    assert values["axis"]["side_components"] == 1
    assert values["axis"]["branch_nodes"] == 1


def test_door_side_determines_frontage_and_only_documented_openings_count():
    import shapely as sh

    from experiments.layout11.survey_geometry import door_spans

    shapes = {"x": sh.box(0, 0, 8, 4), "p": sh.box(8, 0, 11, 4)}
    doors = [
        {
            "type": "access",
            "source": "p",
            "target": "x",
            "openings": [{"kind": "door", "position_px": [8, 1]}],
        },
        {
            "type": "service",
            "source": "x",
            "target": "p",
            "openings": [{"kind": "door", "position_px": [8, 2]}],
        },
    ]
    g = nx.Graph([("x", "p")])
    args = (doors, g, shapes, {"x": "consultation", "p": "hall"}, {"x"}, 4)
    assert door_spans(*args) == [
        {"room": "x", "host": "p", "side": "right", "frontage_u": 1.0, "depth_u": 2.0}
    ]
    g.remove_edge("x", "p")
    assert door_spans(*args) == []


def test_unlabelled_internal_holes_are_neither_courtyards_nor_gardens():
    from shapely import box

    from experiments.layout11.survey_geometry import shell

    mass = box(0, 0, 20, 10) - box(3, 3, 7, 7) - box(9, 3, 13, 7) - box(14, 3, 18, 7)
    gardens = [
        {"type": "landscape", "polygon_px": [(3, 3), (7, 3), (7, 7), (3, 7)]},
        {"type": "courtyard", "polygon_px": [(9, 3), (13, 3), (13, 7), (9, 7)]},
        {"type": "courtyard", "polygon_px": [(20, 3), (24, 3), (24, 7), (20, 7)]},
    ]
    for record in shell({"wing": mass}, gardens, 2).values():
        assert record["major_holes"] == 3
        assert record["enclosed_named"] == record["enclosed_landscape"] == 1
        assert record["hull_fill"] == 1
