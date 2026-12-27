"""Acceptance checks for the offline, training-only ordering term."""
import json
from pathlib import Path

import pytest

import prior


def test_rebuild_from_frozen_train_partition_matches_published_prior():
    data = prior.build()
    assert data == json.loads(Path(prior.__file__).with_suffix(".json").read_text(encoding="utf8"))
    assert data["population"]["train_plans"] == 88
    assert data["population"]["train_sources"] == 83
    assert data["population"]["eligible_segments"] == 231
    assert data["population"]["profile_sources"] == 41


def test_holdout_source_is_excluded_before_opening_organization_files():
    split = {"partitions": {"train": ["01"], "val": ["02"], "test": ["03"]},
             "source_groups": {"one": ["01"], "two": ["02", "03"]}}
    run = {"partitions": {"train": {"sample_ids": ["01"]}}}
    assert prior.training_sources(split, run) == {"01": "one"}
    split["source_groups"]["one"].append("03")
    with pytest.raises(ValueError, match="source also present"):
        prior.training_sources(split, run)
    split["partitions"]["train"].append("03")
    with pytest.raises(ValueError, match="split mismatch"):
        prior.training_sources(split, run)


def test_one_service_window_cannot_make_a_staff_branch():
    plan = {
        "room_assignments": [
            dict(space_id="A", source_type="corridor",
                 geometry=dict(oriented_short_px=3, oriented_long_px=12)),
            dict(space_id="B", source_type="corridor"),
            dict(space_id="C", source_type="office", candidate_organization_id="X"),
            dict(space_id="D", source_type="staff_support", candidate_organization_id="X"),
        ],
        "organizations": [dict(id="X", kind="observed_region", members=["C", "D"])],
        "original_reviewed_access_edges": [["A", "B"]],
        "raw_typed_relations": [{"type": "service", "source": "A", "target": "C"}],
    }
    assert list(prior.segments(plan)) == []
    plan["original_reviewed_access_edges"].extend([["A", "C"], ["D", "A"]])
    assert list(prior.segments(plan)) == [(1, 1, 4)]


def test_prior_is_dimensionless_and_never_rejects_rare_loads():
    assert prior.penalty([1]) < prior.penalty([17]) < float("inf")
    assert prior.penalty([1, 2], [15, 6], [3, 2]) == prior.penalty([2, 1], [20, 30], [60, 150])
    assert prior.penalty([2], [15], [3]) < prior.penalty([2], [90], [3])
    assert prior.penalty([2], degrees=[1]) < prior.penalty([2], degrees=[12])
    with pytest.raises(ValueError):
        prior.penalty([1, 2], [3], [4])
