"""Adversarial examples for the optional offline clearance study."""

from experiments.layout10.clearance import clear


def sample():
    return {
        "rooms": [{"id": "a", "clear": [0, 0, 5, 6], "kind": "office", "approach": [1, 3, 3, 5]}],
        "doors": [
            {
                "segment": [[1, -0.08], [2.2, -0.08]],
                "spaces": ["a", "outside"],
                "kind": "single",
                "leaves": [{"hinge": [1.05, 0], "tip": [1.05, 1.1]}],
                "sliders": [],
                "clear_width": 1.06,
                "id": "D",
            }
        ],
        "furniture": [],
    }


def test_leaf_and_clear_width_are_measured():
    p = sample()
    assert clear(p, 0.9) == []
    assert clear(p, 1.1) == [["a", "width", "office", "D"]]
    p["doors"][0]["leaves"][0] = {"hinge": [1.4, 0], "tip": [1.4, 1.1]}
    assert clear(p, 0.6) == [["a", "throat", "office", "D"]]


def test_corridor_pinched_beyond_the_threshold():
    p = sample()
    p["furniture"] = [{"room_id": "a", "box": [0, 2, 4.25, 2.4]}]
    assert clear(p, 0.6) == []
    assert clear(p, 0.9) == [["a", "split", "office", "D"]]


def test_staff_entrance_leaf_forces_a_side_door_shift_without_changing_rooms():
    from tools.layout10.doors import opening
    from tools.layout10.walls import network

    rooms = [
        {
            "id": "passage",
            "kind": "corridor",
            "box": [0, 0, 5, 2.8],
            "clear": [0.08, 0.08, 4.92, 2.72],
            "group": "a",
        },
        {
            "id": "clinic",
            "kind": "consultation",
            "box": [0, 2.8, 5, 7],
            "clear": [0.08, 2.88, 4.92, 6.92],
            "group": "b",
        },
    ]
    walls = network(rooms)
    side = next(w for w in walls if len(w["spaces"]) == 2)
    end = next(w for w in walls if w["axis"] == [[0, 0], [0, 2.8]])
    exterior = opening(end, ["passage", "entry"], "double", 0.5, 1.8, "staff", "E-staff")
    interior = opening(side, ["clinic", "passage"], "single", 0.32, 1.2, "all", "D-clinic")
    p = {"walls": walls, "rooms": rooms, "doors": [interior, exterior], "furniture": []}
    assert clear(p, 0.9) == [["passage", "throat", "corridor", "D-clinic"]]
    from experiments.layout10.refine import adjust

    updated = adjust(p)
    assert updated["doors"][0]["offset"] > 0.8
    assert updated["doors"][0]["clear_width"] == interior["clear_width"]
    assert p["doors"][0]["offset"] == 0.32
    assert updated["rooms"] == p["rooms"] and updated["doors"][1] == exterior
    assert not clear(updated, 0.9)

    p["changes"] = {"clinic": "widen"}
    assert adjust(p)["doors"] == p["doors"]


def test_fixed_service_window_keeps_its_location_and_the_same_approach_host():
    from experiments.layout10.refine import adjust
    from tools.layout10.doors import opening
    from tools.layout10.walls import network

    rooms = [
        {
            "id": "passage",
            "kind": "corridor",
            "box": [0, 0, 3.4, 3],
            "clear": [0.08, 0.08, 3.32, 2.92],
            "group": "a",
        },
        {
            "id": "counter",
            "kind": "pharmacy_counter",
            "box": [0, 3, 3.4, 8],
            "clear": [0.08, 3.08, 3.32, 7.92],
            "group": "b",
        },
    ]
    walls = network(rooms)
    side = next(w for w in walls if len(w["spaces"]) == 2)
    end = next(w for w in walls if w["axis"] == [[0, 0], [0, 3]])
    doors = [
        opening(end, ["passage", "approach"], "double", 0.6, 1.8, "staff", "E-staff"),
        opening(side, ["counter", "passage"], "single", 0.32, 1.2, "staff", "D-counter"),
        opening(side, ["counter", "passage"], "window", 1.87, 1.2, "patient", "S-counter"),
    ]
    p = {"rooms": rooms, "walls": walls, "doors": doors, "furniture": []}
    assert clear(p, 0.9) == [["passage", "throat", "corridor", "D-counter"]]
    updated = adjust(p)
    assert updated["doors"][1:] == doors[1:]
    assert updated["doors"][0]["wall_id"] == end["id"]
    assert updated["doors"][0]["offset"] == 0.2
    assert clear(updated, 0.9) == []
