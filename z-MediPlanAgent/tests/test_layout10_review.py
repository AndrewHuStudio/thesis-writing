"""Independent measurements for issued axial rectangles and opening segments."""

from copy import deepcopy
from math import dist, hypot

import pytest

from tools.layout10.review import check, paths


def rect(x, y, u, v):
    return {"polygon": {"exterior": [[x, y], [u, y], [u, v], [x, v]], "holes": []}}


def room(key, kind, x, y, u, v):
    area = (u - x - 0.16) * (v - y - 0.16)
    return {
        "id": key,
        "name": key,
        "group": "A",
        "kind": kind,
        "box": [x, y, u, v],
        "clear": [x + 0.08, y + 0.08, u - 0.08, v - 0.08],
        "net": area,
        "target": area if kind != "corridor" else None,
        "seats": 6 if kind == "hall" else 0,
    }


def door(key, start, end, p, q, role="all", kind="single"):
    return {
        "id": key,
        "kind": kind,
        "role": role,
        "spaces": [start, end],
        "segment": [p, q],
        "width": dist(p, q),
        "clear_width": dist(p, q) - 0.1,
    }


def strip():
    anchor = "topology:lobby:1"
    site = {
        "units": "m",
        "boundary": rect(-5, -5, 15, 12),
        "buildable_areas": [rect(-2, -2, 10, 8)],
        "entrance_anchors": [{"id": anchor, "point": [-5, 1]}],
    }
    rooms = [
        room("walk", "corridor", 0, 0, 8, 2),
        room("wait", "hall", 0, 2, 4, 6),
        room("visit", "consultation", 4, 2, 8, 6),
    ]
    doors = [
        door("entry", "walk", anchor, [0, 0.4], [0, 1.6], "patient", "automatic"),
        door("lounge", "walk", "wait", [1.4, 2], [2.6, 2], kind="open"),
        door("clinic", "visit", "walk", [5.4, 2], [6.6, 2]),
    ]
    return {"layout_site": site}, {"rooms": rooms, "doors": doors}


def test_measures_issued_geometry_without_mutating_the_plan_or_using_its_score():
    project, plan = strip()
    plan["metrics"] = {"patient_m": 1, "cycles": 98}
    before = deepcopy(plan)
    m, issues = check(project, plan, [("visit", "wait")])
    assert not issues
    assert plan == before
    assert m["cycles"] == m["staff_wait"] == 0
    assert m["traffic_share"] == pytest.approx(1 / 3, abs=1e-5)
    assert m["footprint_m2"] == pytest.approx(8.32 * 6.32)
    assert m["seats"] == 6 and m["area_error"] == pytest.approx(0)
    # Entry to waiting, waiting to clinic, then clinic back to entry.
    assert m["patient_m"] == pytest.approx(2.8 + hypot(1.6, 0.6) + 8.8 + 2.8 + hypot(5.6, 0.6), abs=1e-4)
    assert m["staff_m"] == pytest.approx(2.8 + hypot(5.6, 0.6), abs=1e-4)
    assert m["staff_detour"] == pytest.approx(m["staff_m"] / hypot(6, 3), abs=1e-4)
    assert m["delivery_detour"] is None
    journey = paths(project, plan)["patient"][0]
    assert journey["rooms"] == ["walk", "wait", "walk", "visit", "walk"]
    assert journey["length_m"] == m["patient_m"]


def test_net_area_wall_thickness_and_site_are_not_certified_by_the_axis_boxes():
    project, plan = strip()
    # A 5 cm margin accommodates the wall centre line, but not the outside face.
    project["layout_site"]["buildable_areas"] = [rect(-2, -2, 8.05, 8)]
    project["fixed_objects"] = [rect(1, 6.1, 2, 7)]
    room_data = plan["rooms"][2]
    room_data["clear"][0] += 0.2
    m, issues = check(project, plan)
    assert m["outside_m2"] == pytest.approx(6.32 * 0.11)
    assert m["fixed_overlap_m2"] == pytest.approx(0.06)
    assert m["area_error"] == pytest.approx(0.768)
    assert {
        "outside_buildable",
        "fixed_overlap",
        "reported_area:visit",
        "incorrect_inset:visit",
        "net_area:visit",
    } <= set(issues)


def test_access_uses_valid_openings_and_reports_the_affected_room():
    project, plan = strip()
    plan["doors"][2]["role"] = "staff"
    m, issues = check(project, plan, [("walk", "missing")])
    assert "patient_unreachable:visit" in issues and "required_wall:walk/missing" in issues
    assert m["patient_m"] is None and m["staff_m"] > 0
    plan["doors"][2]["segment"] = [[5.4, 1.9], [6.6, 1.9]]
    m, issues = check(project, plan)
    assert "off_wall:clinic" in issues and "staff_unreachable:visit" in issues
    assert m["staff_m"] is None


def test_neither_windows_nor_adjacent_clinics_are_through_routes():
    project, plan = strip()
    plan["rooms"].append(room("shop", "registration", 0, -2, 4, 0))
    plan["rooms"].append(room("pick", "pharmacy_counter", 4, -2, 8, 0))
    project["layout_site"]["buildable_areas"] = [rect(-3, -3, 9, 8)]
    for kind, x in (("shop", 0), ("pick", 4)):
        plan["doors"].extend(
            [
                door("W" + kind, kind, "walk", [x + 0.3, 0], [x + 1.5, 0], "patient", "window"),
                door("D" + kind, kind, "walk", [x + 2.0, 0], [x + 3.2, 0], "staff"),
            ]
        )
    m, issues = check(project, plan)
    assert not issues and m["extended_m"] > m["patient_m"]
    rx = paths(project, plan)["extended"][0]
    assert rx["stops"][1:-1] == ["shop", "wait", "visit", "pick"]
    assert not {"shop", "pick"} & set(rx["rooms"])
    assert min(p[1] for p in rx["points"]) > 0
    plan["doors"].pop()
    assert "staff_unreachable:pick" in check(project, plan)[1]
    plan["doors"].append(door("connect", "shop", "pick", [4, -1.6], [4, -0.4]))
    assert "staff_unreachable:pick" in check(project, plan)[1]


def test_staff_crosses_waiting_only_when_the_actual_route_uses_it():
    project, plan = strip()
    plan["doors"][2] = door("clinic", "wait", "visit", [4, 3.2], [4, 4.4])
    m, issues = check(project, plan)
    assert not issues and m["staff_wait"] == 1
    # The lobby now has two entrances to the hall, one reserved for staff.
    plan["doors"].append(door("shortcut", "wait", "walk", [2.9, 2], [3.9, 2], "staff"))
    assert check(project, plan)[0]["cycles"] == 0
    plan["doors"][-1]["role"] = "all"
    assert check(project, plan)[0]["cycles"] == 1


def test_a_mislabeled_host_or_invalid_door_cannot_supply_connectivity():
    from tools.layout10.walls import network

    project, plan = strip()
    plan["walls"] = network(plan["rooms"])
    for row in plan["doors"]:
        host = next(
            w
            for w in plan["walls"]
            if set(row["spaces"]) == set(w["spaces"])
            or row["id"] == "entry"
            and w["axis"] == [[0, 0], [0, 2]]
        )
        row["wall_id"] = host["id"]
    plan["doors"][2]["wall_id"] = plan["doors"][1]["wall_id"]
    m, issues = check(project, plan)
    assert "host_mismatch:clinic" in issues
    assert m["patient_m"] is None


def test_patient_doors_are_not_staff_entrances_and_missing_seats_are_not_counted():
    project, plan = strip()
    plan["doors"][2]["role"] = "patient"
    plan["furniture"] = [{"kind": "seat", "room_id": "wait", "box": [0.5, 3, 1.1, 3.6]}]
    plan["rooms"][1]["minimum_seats"] = 2
    m, issues = check(project, plan)
    assert m["seats"] == 1
    assert "staff_unreachable:visit" in issues
    assert "seat_count:wait" in issues and "waiting_capacity:wait" in issues


def test_external_paths_must_clear_the_reserve_and_avoid_other_land():
    project, plan = strip()
    project["fixed_objects"] = [rect(-4, 0, -1, 2)]
    m, issues = check(project, plan)
    assert not issues and m["approach_m"] > 5
    project["fixed_objects"] = [rect(-4, -5, -1, 12)]
    m, issues = check(project, plan)
    assert "approach_blocked:entry" in issues
    assert m["patient_m"] is None


def test_fixture_approach_is_used_as_the_endpoint_and_a_filled_opening_is_impassable():
    from shapely import box
    from shapely.geometry import mapping

    project, plan = strip()
    approach = (5.4, 2.08, 6.6, 4.68)
    plan["rooms"][2]["approach"] = list(approach)
    points = paths(project, plan)["patient"][0]["points"]
    assert any(tuple(p) == pytest.approx((6, 3.38)) for p in points)
    plan["solid"] = mapping(box(4, 1.92, 8, 2.08))
    m, issues = check(project, plan)
    assert "solid_blockage:clinic" in issues
    assert m["patient_m"] is None


def test_turn_through_entrance_avoids_open_leaf_and_follows_the_measured_detour():
    from shapely import LineString

    project, plan = strip()
    plan["doors"][0].update(
        kind="double",
        leaves=[
            {"hinge": [0.08, 0.45], "tip": [0.63, 0.45]},
            {"hinge": [0.08, 1.55], "tip": [0.63, 1.55]},
        ],
    )
    plan["doors"][1]["segment"] = [[0.15, 2], [1.05, 2]]
    plan["doors"][1].update(width=0.9, clear_width=0.9)
    route = paths(project, plan)["patient"][0]
    track = LineString(route["points"])
    leaf = LineString([[0.08, 1.55], [0.63, 1.55]])
    assert track.distance(leaf) > 0.01
    assert track.length == pytest.approx(route["length_m"], abs=0.0001)
    assert not check(project, plan)[1]


def test_a_required_waiting_stop_must_not_be_bypassable_even_with_service_trips():
    project, plan = strip()
    project["waiting_units"] = [{"hall": "wait", "serves": ["visit"], "minimum_seats": 5}]
    project["joint_program"] = {"mandatory_halls": ["wait"]}
    m, issues = check(project, plan)
    assert m["patient_count"] == 1 and "bypass:wait/visit" in issues
    plan["doors"][2] = door("clinic", "wait", "visit", [4, 3.2], [4, 4.4])
    m, issues = check(project, plan)
    assert not issues and m["mandatory_count"] == 1 and m["staff_wait"] == 1
    project["waiting_units"][0]["minimum_seats"] = 7
    assert "waiting_capacity:wait" in check(project, plan)[1]


def test_missing_dispensing_interface_is_detected_and_does_not_admit_passage():
    project, plan = strip()
    project["layout_interfaces"] = [{"kind": "service", "from_id": "wait", "to_id": "visit", "id": "service"}]
    assert "required_window:service" in check(project, plan)[1]
    plan["doors"].append(door("window", "wait", "visit", [4, 3], [4, 4.5], "patient", "window"))
    assert not check(project, plan)[1]
    assert check(project, plan)[0]["staff_wait"] == 0


def test_furniture_across_a_hall_must_not_silently_permit_passage():
    project, plan = strip()
    plan["doors"][2] = door("clinic", "wait", "visit", [4, 3.2], [4, 4.4])
    plan["furniture"] = [{"kind": "partition", "room_id": "wait", "box": [2.5, 2.08, 2.6, 5.92]}]
    plan["furniture"].extend(
        {"kind": "seat", "room_id": "wait", "box": [0.15, 2.3 + i * 0.6, 0.7, 2.85 + i * 0.6]}
        for i in range(6)
    )
    m, issues = check(project, plan)
    assert "patient_unreachable:visit" in issues and m["patient_count"] == 0
    plan["furniture"][0]["box"][3] = 5.2
    m, issues = check(project, plan)
    assert not issues and m["patient_count"] == 1
    assert any(y >= 5.2 for x, y in paths(project, plan)["patient"][0]["points"])
