"""Check goal-scale candidates against the shared geometry validator."""

from copy import deepcopy

import pytest
from shapely import Polygon, union_all

from core.store import Store
from core.tools import ToolError
from experiments.layout_multiscale import METHODS, SMALL_ADAPT
from experiments.layout_scale_cases import publish_case
from tools.layout_contract import BRIEF_KEY, TOPOLOGY_KEY
from tools.layout_generation import Strategy, generate_candidate
from tools.layout_geometry import audit_layout


@pytest.mark.parametrize("scale,count,strategies", [
    (1, 23, SMALL_ADAPT),
    (2, 63, METHODS[:2]),
    (3, 154, METHODS[:2]),
])
def test_candidates_preserve_required_objects_and_differ_in_form(tmp_path, scale, count, strategies):
    store = Store(tmp_path / "project.sqlite3")
    request, primary = publish_case(store, scale)
    original = store.read([BRIEF_KEY, TOPOLOGY_KEY])
    topology = original[TOPOLOGY_KEY][1]
    expected = {row["id"]: row["room_id"] for row in topology["instances"]}
    candidates = []
    for strategy in strategies:
        layout, details = generate_candidate(store, request, primary, strategy)
        assert len(layout["spaces"]) == count
        assert {row["id"]: row["room_id"] for row in layout["spaces"]} == expected
        assert not details["unplaced_openings"]
        assert generate_candidate(store, request, primary, strategy) == (layout, details)
        report = audit_layout(store, layout)
        assert report["status"] == "passed"
        assert not report["entrances"]["missing_ids"]
        assert all(not assignment["missing_ids"] for assignment in report["entrances"]["assignments"])
        assert len(report["circulation"]) == len(topology["instance_plan"]["circulation"])
        assert all(row["status"] == "realized" for row in report["circulation"])
        candidates.append(union_all([Polygon(row["polygon"]["exterior"], row["polygon"]["holes"])
                                     for row in layout["spaces"]]))
    assert candidates[0].symmetric_difference(candidates[1]).area > 50
    assert store.read([BRIEF_KEY, TOPOLOGY_KEY]) == original


def test_tight_site_keeps_failed_geometry_for_verification(tmp_path):
    store = Store(tmp_path / "project.sqlite3")
    request, primary = publish_case(store, 1)
    tight = deepcopy(request)
    tight["site"]["buildable_areas"][0]["polygon"]["exterior"] = [[3, 3], [13, 3], [13, 13], [3, 13]]
    candidate, diagnostics = generate_candidate(store, tight, primary, SMALL_ADAPT[0])
    assert diagnostics["outside_area_estimate_m2"] > 100
    assert len(candidate["spaces"]) == 23
    report = audit_layout(store, candidate)
    assert report["status"] == "failed"
    assert any(row["code"] == "space_outside_buildable" for row in report["issues"])


def test_rejects_unavailable_primary_corridor_and_invalid_profile(tmp_path):
    store = Store(tmp_path / "project.sqlite3")
    request, _ = publish_case(store, 1)
    with pytest.raises(ToolError) as error:
        generate_candidate(store, request, ["topology:unknown:1"], SMALL_ADAPT[0])
    assert error.value.code == "unsupported_layout_graph"
    assert error.value.affected_entities == ["topology:unknown:1"]
    with pytest.raises(ValueError, match="positive integer"):
        Strategy("invalid_depth", -1, 0, 0)
