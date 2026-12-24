from experiments.campus.run import frozen
from experiments.campus.whole_intent import commission
from layout_engine.unit_fit import proposal
from layout_engine.building_review import itineraries
from layout_engine.yard_fit import assess


def test_program_and_public_edges():
    p = frozen("M")
    g, s = commission(p)
    g2, s2 = commission(p, True)
    assert s == s2 and len(set(s) & p["rooms"].keys()) == 88
    assert g["relations"][3:] == g2["relations"][3:]
    assert g["relations"][1]["a"] == "hall"
    assert g2["relations"][1]["a"] == "clinic"
    assert "T18" not in {t["id"] for t in p["trips"]}


def test_window_is_destination_only():
    p = dict(trips=[dict(role="patient", gate="main", stops=["@", "A", "B"], id="T")])
    g = dict(nodes={"lobby": dict(transit=True), "A": {}, "B": {}})
    d = dict(kind="window", a="lobby", b="A", roles=["patient"], id="w")
    check = dict(access=dict(patient=[["@main", "lobby"], ["A", "B"]]), verified=["w"])
    errors = []
    legs = itineraries(p, g, dict(doors=[d]), check, errors)
    assert errors == ["T patient disconnected $A B"]
    assert legs["T"] == [["@main", "lobby", "$A"]]


def test_narrow_void_cannot_be_registered_as_court():
    g = dict(nodes={k: dict(group="public") for k in "abcd"})
    r = dict(boxes=dict(a=[0, 0, 12, 2], b=[0, 2, 4, 12], c=[8, 2, 12, 12], d=[4, 10, 8, 12]))
    courts, audit = assess(g, r)
    assert not courts and audit["axis_holes"] == 1


def test_work_room_is_not_a_shortcut():
    from layout_engine.building_review import staff_access

    g = dict(
        nodes={
            "team": dict(kind="traffic", transit=True),
            "care": dict(kind="room"),
            "rear": dict(kind="traffic", transit=True),
        }
    )
    check = dict(access=dict(staff=[["@staff", "team"], ["team", "care"], ["care", "rear"]]))
    errors = []
    staff_access(g, check, errors)
    assert errors == ["staff access rear"]
    check["access"]["staff"].append(["team", "rear"])
    errors = []
    staff_access(g, check, errors)
    assert not errors
