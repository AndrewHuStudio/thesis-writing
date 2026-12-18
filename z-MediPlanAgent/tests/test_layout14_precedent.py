"""Protect the distinction between structural evidence, estimated room sizes, and graph links."""

import pytest

from experiments.layout14.precedent import (
    CHAINS,
    EXAMPLES,
    calibrate,
    clinic,
    host_pairs,
    metric,
)


def test_documented_grid_and_dimension_only_chains_stay_distinct():
    assert EXAMPLES["24"][0] == "explicit"
    assert calibrate(CHAINS["24"][0], 0)["total_mm"] == 65400
    assert EXAMPLES["12"][0] == "inferred"
    assert CHAINS["12"][0][2][:2] == [3900, 3900]
    assert {k for k, rec in EXAMPLES.items() if rec[0] != "none"} == set(CHAINS)
    for records in CHAINS.values():
        assert len(records) == 2
        for axis, record in enumerate(records):
            assert calibrate(record, axis)["px_per_m"] > 0


def test_unreadable_or_mismatched_scales_cannot_generate_sizes():
    assert metric((0, 0, 40, 40), {"left"}, None) is None
    with pytest.raises(ValueError, match="alignment"):
        calibrate(((0, 0, 400, 100), [10, 120, 300], [7800, 7800]), 0)


def test_distorted_rasters_use_each_axis_and_require_a_consistent_door_side():
    assert metric((0, 0, 100, 80), {"left", "right"}, (20, 25)) == {"front_m": 3.2, "depth_m": 5}
    assert metric((0, 0, 100, 80), {"top"}, (20, 25)) == {"front_m": 5, "depth_m": 3.2}
    assert metric((0, 0, 100, 80), {"left", "top"}, (20, 25)) is None


def test_unknown_scope_is_not_an_outpatient_room_and_hosts_are_distinct():
    node = {"eligible": True, "kind": "consultation", "scope": "outpatient"}
    assert clinic(node)
    assert not clinic(node | {"scope": "unknown"})
    assert not clinic(node | {"scope": "emergency"})
    hosts = host_pairs({"X": {("A", "left"), ("B", "right")}, "Y": {("C", "top")}})
    assert hosts["X"]["opposed"] and not hosts["Y"]["opposed"]
