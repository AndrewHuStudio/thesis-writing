"""Client-side checks on Layout10 experiments, independent of design choices."""

from shapely import Point, Polygon


def geometry(record):
    p = record["polygon"]
    return Polygon(p["exterior"], p["holes"])


def check_project(item):
    project = item["project"]
    assert set(project) == {"layout_site", "fixed_objects"}
    site = project["layout_site"]
    parcel = geometry(site["boundary"])
    buildable = geometry(site["buildable_areas"][0])
    assert parcel.is_valid and buildable.is_valid and parcel.contains(buildable)
    for entry in site["entrance_anchors"]:
        assert Point(entry["point"]).distance(parcel.boundary) < 1e-6
    for obstacle in project["fixed_objects"]:
        assert buildable.contains(geometry(obstacle))


def test_live_commissions_hold_back_internal_design():
    from experiments.layout10.test_agent import live

    batch = live("pilot")
    assert batch == live("pilot") and batch != live("second")
    assert len(batch) == 9
    assert {(c["level"], c["scale"]) for c in batch} == {(l, s) for l in "ABC" for s in (0, 2, 4)}
    for item in batch:
        check_project(item)
        assert item["source"] == "synthetic"
        assert len(item["project"]["layout_site"]["entrance_anchors"]) == 3
        assert ("schedule" in item) == (item["level"] == "C")
        assert item["request"]


def test_new_commissions_retain_sources_inventory_and_client_constraints():
    import json
    from collections import Counter

    from experiments.layout10.test_agent import BANDS, make

    items = make("unit-test")
    assert len(items) == len({i["id"] for i in items}) == 21
    assert items == json.loads(json.dumps(make("unit-test")))
    assert sorted(Counter(c["scale"] for c in items).values()) == [3, 3, 3, 4, 4, 4]
    assert Counter(c["source"] for c in items) == {"synthetic": 9, "outline_proxy": 6, "derived": 6}
    for item in items:
        check_project(item)
        assert item["level"] == "C" and item["required"] == [["药房", "取药区"]]
        target = (17, 34, 68, 102, 136, 204)[item["scale"]]
        actual = sum(r["count"] for r in item["schedule"] if r["kind"] != "hall")
        if item["source"] == "synthetic":
            low, high = BANDS[item["scale"]]
            assert low <= actual <= high
            for row in item["schedule"]:
                if row["kind"] == "consultation":
                    clause = f"{row['group']}{row['count']}间各{row['area']}"
                    assert clause in item["request"]
        else:
            assert actual == target
        if item["source"] == "outline_proxy":
            assert item["origin"]["survey_scale"] is None
            assert item["origin"]["entries"]
            if item["origin"]["sample"] == "51":
                assert item["project"]["fixed_objects"][0]["kind"] == "court"
        assert not any(k in item["project"] for k in ("joint_program", "waiting_units", "layout_interfaces"))
    assert len({str(item["project"]) for item in items}) == len(items)
    assert all(items[i]["schedule"] == items[i + 1]["schedule"] for i in range(0, 12, 2))
    assert len({str(i["schedule"]) for i in items if i["source"] == "synthetic"}) == 9


def test_change_targets_a_real_door_without_mutating_the_published_plan():
    from copy import deepcopy

    from experiments.layout10.test_agent import change

    plan = {
        "rooms": [
            {"id": "p", "name": "挂号", "kind": "registration", "group": "前台"},
            {"id": "d", "name": "诊室", "kind": "consultation", "group": "全科"},
            {"id": "h", "name": "廊", "kind": "corridor", "group": "交通"},
        ],
        "doors": [
            {"id": "window", "spaces": ["p", "h"], "kind": "window"},
            {"id": "door", "spaces": ["h", "d"], "kind": "single"},
        ],
    }
    saved = deepcopy(plan)
    edit = change("retry", plan)
    assert plan == saved and edit == change("retry", plan)
    assert edit["room_id"] == "d" and edit["door_id"] == "door"
    assert edit["action"] in {"widen", "reverse", "sliding"} and "诊室" in edit["request"]
    assert {change(str(i), plan)["action"] for i in range(24)} == {"widen", "reverse", "sliding"}


def fixture_plan():
    """Small dimensioned plan with two 3.8 m squares to check the independent reader."""
    from shapely import LineString, box, union_all
    from shapely.geometry import mapping

    from experiments.layout10.test_agent import project

    case = {
        "project": project(box(-2, -2, 10, 6), box(-1, -1, 9, 5), [(2, -2)]),
        "level": "C",
        "schedule": [{"group": "诊疗", "name": "检查", "kind": "examination", "count": 1, "area": 14.44}],
    }
    rooms = [
        {
            "id": "c",
            "group": "公共",
            "name": "走廊",
            "kind": "corridor",
            "box": [0, 0, 4, 4],
            "clear": [0.1, 0.1, 3.9, 3.9],
            "net": 14.44,
            "target": None,
            "seats": 0,
        },
        {
            "id": "e",
            "group": "诊疗",
            "name": "检查",
            "kind": "examination",
            "box": [4, 0, 8, 4],
            "clear": [4.1, 0.1, 7.9, 3.9],
            "net": 14.44,
            "target": 14.44,
            "seats": 0,
        },
    ]
    axes = [
        ([0, 0], [4, 0], ["c"]),
        ([4, 0], [4, 4], ["e", "c"]),
        ([0, 0], [0, 4], ["c"]),
        ([0, 4], [4, 4], ["c"]),
        ([4, 4], [8, 4], ["e"]),
        ([8, 4], [8, 0], ["e"]),
        ([8, 0], [4, 0], ["e"]),
    ]
    walls = [
        {"id": f"w{i}", "spaces": ids, "thickness": 0.2, "axis": [a, b]} for i, (a, b, ids) in enumerate(axes)
    ]
    doors = [
        {
            "id": "outer",
            "kind": "open",
            "segment": [[1, 0], [3, 0]],
            "spaces": ["c", "topology:lobby:1"],
            "role": "patient",
            "width": 2,
            "clear_width": 2,
            "wall_id": "w0",
            "leaves": [],
        },
        {
            "id": "inner",
            "kind": "open",
            "segment": [[4, 1], [4, 3]],
            "spaces": ["e", "c"],
            "role": "all",
            "width": 2,
            "clear_width": 2,
            "wall_id": "w1",
            "leaves": [],
        },
    ]
    solid = union_all([LineString(w["axis"]).buffer(0.1, cap_style="square") for w in walls])
    solid -= box(1, -1, 3, 1)
    solid -= box(3, 1, 5, 3)
    plan = {"rooms": rooms, "walls": walls, "doors": doors, "furniture": [], "solid": mapping(solid)}
    return case, plan


def test_audit_recomputes_net_area_and_ignores_service_windows_for_reachability():
    from experiments.layout10.audit_site import check

    case, plan = fixture_plan()
    assert check(case, plan)["ok"]
    plan["rooms"][1]["clear"][2] = 7.7
    plan["doors"][1]["kind"] = "window"
    result = check(case, plan)
    assert not result["ok"]
    assert "net_area:e" in result["issues"] and "unreachable:e" in result["issues"]


def test_space_overlap_fixed_objects_and_missing_schedule_block_acceptance():
    from experiments.layout10.audit_site import check

    case, plan = fixture_plan()
    case["schedule"][0]["count"] = 2
    case["project"]["fixed_objects"].append(
        {
            "id": "garden",
            "kind": "court",
            "polygon": {"exterior": [[1, 1], [3, 1], [3, 2], [1, 2]], "holes": []},
        }
    )
    plan["rooms"][1]["box"][0] = 3.95
    result = check(case, plan)
    assert not result["ok"]
    assert {"schedule", "fixed:garden", "overlap:c:e"} <= set(result["issues"])


def test_client_reader_flags_reported_sweep_crossing_a_cabinet():
    from math import cos, pi, sin

    from experiments.layout10.audit_site import check

    case, plan = fixture_plan()
    hinge = [4.1, 1.1]
    arc = [[4.1 + 1.8 * sin(i * pi / 16), 1.1 + 1.8 * cos(i * pi / 16)] for i in range(9)]
    plan["doors"][1].update(
        kind="single",
        clear_width=1.76,
        frame=[[[3.9, 1], [4.1, 1], [4.1, 1.1], [3.9, 1.1]], [[3.9, 3], [4.1, 3], [4.1, 2.9], [3.9, 2.9]]],
        leaves=[{"hinge": hinge, "tip": arc[-1], "arc": arc, "sweep": [hinge] + arc}],
    )
    assert check(case, plan)["ok"]
    plan["furniture"].append({"room_id": "e", "kind": "cabinet", "box": [4.3, 1.3, 5.1, 2.2]})
    result = check(case, plan)
    assert not result["ok"] and "swing_furniture:inner:0" in result["issues"]


def test_unchanged_door_cannot_pass_a_widening_request():
    from copy import deepcopy

    from experiments.layout10.audit_site import check_change

    case, plan = fixture_plan()
    request = {"door_id": "inner", "room_id": "e", "action": "widen"}
    before = deepcopy(plan)
    before["doors"][1].update(clear_width=1.8, width=1.8, segment=[[4, 1.1], [4, 2.9]])
    assert not check_change(case, before, before, request)["ok"]
    assert check_change(case, before, plan, request)["ok"]
    plan["rooms"][1]["name"] = "库房"
    assert not check_change(case, before, plan, request)["ok"]


def test_missing_wall_and_invalid_clear_width_do_not_pass_by_self_report():
    from experiments.layout10.audit_site import check

    case, plan = fixture_plan()
    plan["walls"].pop()
    plan["doors"][1]["clear_width"] = 1.3
    result = check(case, plan)
    assert not result["ok"]
    assert {"wall_coverage:e", "door_width:inner"} <= set(result["issues"])


def test_independent_receipts_never_overwrite_seeds_or_lose_timeouts(tmp_path):
    import json

    import pytest

    from experiments.layout10.test_agent import issue, log_event

    folder = tmp_path / "demo"
    issue(folder, "live", "demo-seed")
    with pytest.raises(FileExistsError):
        issue(folder, "live", "other-seed")
    batch = json.loads((folder / "commissions.json").read_text("utf8"))
    assert batch["seed"] == "demo-seed" and len(batch["cases"]) == 9
    ref = batch["cases"][0]["id"]
    log_event(folder, ref, "timeout", {"elapsed": 300})
    log_event(folder, ref, "failed", {"issues": ["no candidate"]})
    ledger = [json.loads(line) for line in (folder / "events.jsonl").read_text("utf8").splitlines()]
    assert [entry["status"] for entry in ledger] == ["timeout", "failed"]
    assert all(entry["case"] == ref for entry in ledger)
