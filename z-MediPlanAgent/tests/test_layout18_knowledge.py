"""Evidence is conditional on access, not room labels or geometric contact alone."""

from experiments.layout18.survey import host_observations


def test_non_door_edges_do_not_authorize_a_waiting_room_connection():
    def node(key, kind, zone, **extras):
        return {
            "id": key,
            "kind": kind,
            "zone": zone,
            "eligible": True,
            "scope": "outpatient",
            "level": "room",
            "tags": [],
            "perimeter": None,
            **extras,
        }

    plan = {
        "id": "synthetic",
        "objects": [
            node("wait", "hall", "Z01", tags=["waiting"]),
            node("aisle", "corridor", "Z02"),
            node("a", "consultation", "Z02", perimeter=1),
            node("b", "consultation", "Z02"),
            node("c", "consultation", "Z06", scope="emergency"),
            node("d", "consultation", "unknown"),
        ],
        "edges": {
            "access": [["aisle", "a"], ["b", "aisle"], ["wait", "c"], ["wait", "d"]],
            "service": [["a", "wait"]],
            "shared_wall": [["b", "wait"]],
        },
        "wall_candidates": [["wait", "a"], ["a", "b"]],
    }
    result = host_observations(plan, {})
    assert len(result) == 1
    aisle, = result
    assert aisle["room_ids"] == ["a", "b"]
    assert not aisle["waiting"]
    assert aisle["exterior"] == [1]
    assert aisle["opposed"] is None
    assert aisle["contacts"] == [["a", "b"]]


def test_only_soft_sizes_and_order_change_on_the_clinic_bank():
    from copy import deepcopy

    from experiments.layout12.commissions import questions
    from tools.layout17.topology import program
    from tools.layout18.knowledge import apply_priors

    commission = program(questions()["Campus"])
    original = deepcopy(commission)
    design = apply_priors(commission)
    assert commission == original
    assert design["brief"] == original["brief"]
    assert design["departments"] == original["departments"]
    assert design["project"] == original["project"]
    assert design["required"] == original["required"]
    assert set(design["precedents"]) == set(original["departments"])
    changed = set()
    for old, new in zip(original["schedule"], design["schedule"], strict=True):
        if new["sector"] != "bank":
            assert old == new
            continue
        assert old | {k: new[k] for k in ("desired", "aspect", "basis")} == new
        assert new["min_area"] <= new["desired"] <= new["max_area"]
        if old["desired"] != new["desired"]:
            changed.add(new["use"])
    assert changed == {"ordinary"}


def test_perimeter_and_opposition_are_conditional_on_measurable_evidence():
    from tools.layout12.priors import load
    from tools.layout18.knowledge import clinic_profile

    allowed = set(load()["ids"])
    for n in range(1, 13):
        data = clinic_profile(n)
        assert {ref.split("/")[0] for ref in data["hosts"]} <= allowed
        assert set(data["sheets"]) <= allowed
        assert data["support"]["waiting"] >= 10
        assert data["support"]["exterior"] >= 5
        assert data["support"]["opposed"] >= 5
        for key in ("wait_rate", "exterior_rate", "opposed_rate"):
            assert 0 <= data[key] <= 1

    # Two-room hosts include 24 drawings, but not all rooms have reliable bearings.
    pair = clinic_profile(2)
    assert pair["support"]["opposed"] == 9
    assert pair["support"]["exterior"] == 22
    assert pair["opposed_rate"] == 0.11111
    assert pair["sheets"] == ["03", "06", "12"]
    assert pair["sample_n"] == 56
    assert pair["front_m"] == 3.862
    assert pair["depth_m"] == 5.216
    pair["hosts"].clear()
    assert clinic_profile(2)["hosts"]


def test_invalid_unit_load_is_not_silently_rounded_or_clipped():
    import pytest

    from tools.layout18.knowledge import clinic_profile

    for n in (True, 0, 13, -1, 2.5):
        with pytest.raises(ValueError, match="consultations"):
            clinic_profile(n)


def test_changed_source_partition_cannot_contribute_training_hosts():
    import pytest

    from experiments.layout18.survey import training_rows
    from tools.layout12.priors import SPLITS_SHA, load

    parts = dict.fromkeys(load()["ids"], "train")
    with pytest.raises(ValueError, match="source partition"):
        training_rows(parts, {"splits.json": "unrecognized"})
    parts["03"] = "test"
    with pytest.raises(ValueError, match="training references"):
        training_rows(parts, {"splits.json": SPLITS_SHA})



