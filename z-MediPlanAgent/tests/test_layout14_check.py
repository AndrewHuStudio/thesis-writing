"""Independent Layout14 acceptance on the physically issued Layout12 test building."""

import json
from copy import deepcopy

import pytest

from tests.test_layout12_review import slab
from tools.layout10.doors import opening
from tools.layout12.review import audit
from tools.layout14.check import inspect
from tools.layout14.check_form import measure


def place(plan, x, y, mode="fixed"):
    column = {"id": "K1", "box": [x - 0.16, y - 0.16, x + 0.16, y + 0.16]}
    plan["grid"] = {"mode": mode, "x": [x], "y": [y], "columns": [column]}


@pytest.fixture()
def building():
    case, plan = slab()
    report = audit(case, plan)
    assert report["ok"]
    return case, plan, report


def test_legacy_plan_measured_from_entities_and_no_mutation(building):
    case, plan, report = building
    plan["metrics"] = {"shared_boundary_m": 999, "columns": 4}
    before = deepcopy(building)
    result = inspect(case, plan, report)
    assert result["ok"]
    m = result["metrics"]
    assert m["columns"] == m["column_loss_m2"] == 0
    assert m["shared_boundary_m"] == pytest.approx(28)
    assert m["gap_inner_m2"] == m["gap_outer_m2"] == 0
    assert building == before
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    report.update(ok=False, issues=["geometry_blocked"])
    assert "geometry_blocked" in inspect(case, plan, report)["issues"]


def test_shared_wall_column_counts_only_clear_room_losses(building):
    case, plan, report = building
    place(plan, 4, 8)
    result = inspect(case, plan, report)
    assert result["ok"], result["issues"]
    m = result["metrics"]
    assert m["column_loss_m2"] == pytest.approx(0.0512)
    assert m["column_traffic_m2"] == pytest.approx(0.0256)
    assert m["column_clearance"] == m["column_routes"] == 0
    case["schedule"][0]["min_area"] = case["schedule"][0]["area"]
    assert any(i.startswith("column_area:") for i in inspect(case, plan, report)["issues"])


@pytest.mark.parametrize(
    ("x", "y", "error"),
    [
        (0, 3, "column_opening"),
        (-0.1, 4, "column_outside"),
        (0.65, 8.25, "column_furniture"),
        (6.44, 9.3, "column_furniture"),
        (2, 5.6, "column_route"),
        (0.26, 2, "column_track"),
        (5.5, 6.38, "column_clearance"),
    ],
)
def test_column_mutations_rejected_at_actual_location(building, x, y, error):
    case, plan, report = building
    place(plan, x, y, "joint")
    result = inspect(case, plan, report)
    assert not result["ok"]
    assert any(i.startswith(error + ":") for i in result["issues"]), result["issues"]


def test_swing_swept_area_is_checked_not_just_the_open_leaf(building):
    case, plan, _ = building
    key = "brief:A:1"
    d = next(v for v in plan["doors"] if v["spaces"][0] == key)
    wall = next(v for v in plan["walls"] if v["id"] == d["wall_id"])
    d.update(opening(wall, d["spaces"], "single", d["offset"], d["width"], d["role"], d["id"]))
    report = audit(case, plan)
    assert report["ok"], report["issues"]
    x, y = d["leaves"][0]["hinge"]
    place(plan, x + 0.6, y + 0.75)
    assert any(i.startswith("column_swing:") for i in inspect(case, plan, report)["issues"])


@pytest.mark.parametrize("problem", ["off_axis", "width", "missing", "duplicate", "free", "nan"])
def test_grid_schema_blocks_bogus_column_claims(building, problem):
    case, plan, report = building
    place(plan, 4, 8)
    g = plan["grid"]
    if problem == "off_axis":
        g["x"] = [3]
    if problem == "width":
        g["columns"][0]["box"][0] -= 0.1
    if problem == "duplicate":
        g["columns"] *= 2
    if problem == "missing":
        g["columns"] = []
    if problem == "free":
        g["mode"] = "free"
    if problem == "nan":
        g["x"] = [float("nan")]
    result = inspect(case, plan, report)
    assert not result["ok"]
    json.dumps(result, allow_nan=False)


def blocks(rectangles):
    return {
        "rooms": [
            {"id": str(i), "kind": "consultation", "box": box, "clear": box}
            for i, box in enumerate(rectangles)
        ],
        "doors": [],
    }


def test_uninterrupted_run_counts_even_with_different_room_depths():
    plan = blocks([(2 * i, 0, 2 * i + 2, 3 + i * 0.25) for i in range(8)])
    m = measure({}, plan)
    assert m["longest_row"] == 8
    assert m["dim_count"] == 8
    assert m["shared_boundary_m"] == pytest.approx(sum(3 + i * 0.25 for i in range(7)))


def test_void_and_notch_are_separate_and_shape_is_rigid_motion_invariant():
    boxes = [(0, 0, 1, 5), (1, 0, 3, 1), (3, 0, 4, 5), (1, 4, 3, 5)]
    ring = measure({}, blocks(boxes))
    assert ring["gap_inner_m2"] == pytest.approx(6)
    fork = measure({}, blocks(boxes[:-1]))
    assert fork["gap_outer_m2"] == pytest.approx(8)
    assert fork["gap_inner_m2"] == 0
    moved = blocks([(y + 8, 7 - u, v + 8, 7 - x) for x, y, u, v in reversed(boxes)])
    assert measure({}, moved)["form_hash"] == ring["form_hash"] != fork["form_hash"]


def test_offset_count_distinguishes_facing_partition_ends():
    lower = [(0, 0, 3, 4), (3, 0, 6, 4)]
    aligned = measure({}, blocks([*lower, (0, 6, 3, 10), (3, 6, 6, 10)]))
    shifted = measure({}, blocks([*lower, (0, 6, 3.2, 10), (3.2, 6, 6, 10)]))
    assert aligned["offsets"] == 0 and shifted["offsets"] == 1
    assert aligned["form_hash"] == shifted["form_hash"]


def test_grid_can_omit_intersections_but_not_claim_continuous_bays(building):
    case, plan, report = building
    place(plan, 4, 8)
    plan["grid"]["x"] = [12, 4, 8]
    plan["grid"]["columns"].append({"id": "K2", "box": [11.84, 7.84, 12.16, 8.16]})
    result = inspect(case, plan, report)
    assert result["ok"], result["issues"]
    m = result["metrics"]
    assert m["grid_coverage"] == pytest.approx(2 / 3, abs=1e-6)
    assert m["grid_bays"] == 2 and m["grid_continuity"] == 0
    assert m["grid_x_median_m"] == 4 and m["grid_x_deviation_m"] == 0
    assert m["grid_missing"] == 1 and "grid_missing" in m["warnings"]
    assert m["column_wall_m2"] == pytest.approx(0.1024)
    assert m["column_max_error_m"] == 0


def test_approaches_are_checked_as_drawn(building):
    case, plan, report = building
    place(plan, 4, 8)
    # An incorrect preceding segment should be caught even when the building path is still clear.
    report["entries"]["west"]["approach"].insert(1, [4, 8])
    result = inspect(case, plan, report)
    assert not result["ok"] and result["metrics"]["column_approaches"] == 1
    assert "column_route:K1/approach/west" in result["issues"]


def test_window_and_wall_coincidence_are_distinct_conditions(building):
    case, plan, report = building
    place(plan, 4, 8)
    assert inspect(case, plan, report)["ok"]
    wall = next(w for w in plan["walls"] if set(w["spaces"]) == {"brief:Ah:1", "brief:A:1"})
    plan["doors"].append(opening(wall, wall["spaces"], "window", 1, 2, "staff", "S1"))
    # The frozen review is purposely not recomputed. Inspect must measure the additional element.
    assert "column_opening:K1/S1" in inspect(case, plan, report)["issues"]


def test_topology_signature_ignores_labels_but_detects_new_access():
    plan = blocks([(0, 0, 2, 3), (2, 0, 5, 3)])
    for r in plan["rooms"]:
        r["kind"] = "hall"
    plain = measure({}, plan)
    plan["doors"] = [{"id": "a", "kind": "window", "spaces": ["0", "1"], "role": "all"}]
    assert plain["network_hash"] == measure({}, plan)["network_hash"]
    plan["doors"][0]["kind"] = "open"
    joined = measure({}, plan)
    assert joined["network_hash"] != plain["network_hash"]
    plan["rooms"][0]["name"] = "changed"
    plan["rooms"].reverse()
    assert measure({}, plan)["network_hash"] == joined["network_hash"]


def test_actual_spans_include_missing_intermediate_columns(building):
    case, plan, report = building
    place(plan, 1, 1)
    plan["grid"]["x"] = [1, 3, 8, 14]
    plan["grid"]["columns"] += [
        {"id": "K2", "box": [2.84, 0.84, 3.16, 1.16]},
        {"id": "K3", "box": [13.84, 0.84, 14.16, 1.16]},
    ]
    result = inspect(case, plan, report)
    assert result["ok"], result["issues"]
    m = result["metrics"]
    assert m["grid_short_spans"] == m["grid_long_spans"] == m["grid_breaks"] == 1
    assert m["grid_min_span_m"] == 2 and m["grid_max_span_m"] == 11
    assert m["grid_span_details"][1]["ids"] == ["K2", "K3"]
    assert m["grid_span_details"][1]["skipped"] == [[8, 1]]
