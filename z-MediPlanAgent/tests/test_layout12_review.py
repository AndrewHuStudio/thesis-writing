"""End-to-end mutations on a measured slab with two separate patient assignments."""

from copy import deepcopy

import pytest

from tools.layout10.doors import opening
from tools.layout10.walls import network, solids
from tools.layout12.review import audit


def rectangle(x, y, u, v):
    return {"polygon": {"exterior": [[x, y], [u, y], [u, v], [x, v]], "holes": []}}


def slab():
    site = {
        "units": "m",
        "boundary": rectangle(-4, -4, 20, 14),
        "buildable_areas": [rectangle(-2, -2, 18, 12)],
        "entrance_anchors": [
            {"id": "east", "point": [20, 3], "role": "patient", "groups": ["A"]},
            {"id": "west", "point": [-4, 3], "role": "patient", "groups": ["B"], "primary": True},
        ],
    }
    project = {"layout_site": site, "fixed_objects": [], "waiting_units": [], "lobby_min": 60}
    case = {"project": project, "schedule": [], "required": []}
    rooms, items = [], []

    def add(key, group, kind, x, y, u, v):
        net = (u - x - 0.16) * (v - y - 0.16)
        rid = key if kind == "lobby" else f"brief:{key}:1"
        rooms.append(
            {
                "id": rid,
                "kind": kind,
                "group": group,
                "name": key,
                "box": [x, y, u, v],
                "clear": [x + 0.08, y + 0.08, u - 0.08, v - 0.08],
                "net": net,
                "target": net,
                "seats": int(kind == "hall"),
            }
        )
        if kind != "lobby":
            case["schedule"].append(
                {"key": key, "group": group, "name": key, "kind": kind, "count": 1, "area": net}
            )
        return rid

    add("lobby", "public", "lobby", 0, 0, 16, 6)
    for group, x in (("A", 0), ("B", 8)):
        wait = add(group + "h", group, "hall", x, 6, x + 4, 10)
        consult = add(group, group, "consultation", x + 4, 6, x + 8, 10)
        items.append({"room_id": wait, "kind": "seat", "box": [x + 0.4, 8, x + 1, 8.6]})
        items.append({"room_id": consult, "kind": "desk", "box": [x + 6, 9, x + 7.2, 9.7]})
        project["waiting_units"].append({"hall": wait, "serves": [group], "minimum_seats": 1})
    walls = network(rooms)
    doors = []
    for w in walls:
        if "lobby" not in w["spaces"]:
            continue
        if len(w["spaces"]) == 1:
            if w["normal"][0]:
                end = "west" if w["normal"][0] > 0 else "east"
                doors.append(opening(w, ["lobby", end], "automatic", 2.2, 1.6, "patient", "D-" + end))
        else:
            key = next(k for k in w["spaces"] if k != "lobby")
            doors.append(opening(w, [key, "lobby"], "open", 1, 2, "all", "D-" + key))
    return case, {
        "rooms": rooms,
        "furniture": items,
        "walls": walls,
        "doors": doors,
        "solid": solids(walls, doors),
    }


def test_two_patient_entries_follow_assigned_groups_even_when_the_other_door_is_closer():
    case, plan = slab()
    before = deepcopy(plan)
    report = audit(case, plan)
    assert report["ok"], report["issues"]
    assert plan == before
    trips = report["routes"]["patient"]
    assert {t["target"]: t["stops"][0] for t in trips} == {"brief:A:1": "east", "brief:B:1": "west"}
    assert report["metrics"]["patient_count"] == 2
    assert report["entries"]["west"]["door"] == "D-west"
    case["project"]["layout_site"]["entrance_anchors"].reverse()
    assert audit(case, plan) == report


@pytest.mark.parametrize("failure", ["host", "wall", "furniture", "area", "size", "seat", "first", "lobby"])
def test_mutations_cannot_be_accepted_using_generator_metrics(failure):
    case, plan = slab()
    plan["metrics"] = {"patient_count": 2, "area_error": 0, "collisions": 0}
    if failure == "host":
        plan["doors"][0]["wall_id"] = plan["doors"][1]["wall_id"]
    elif failure == "wall":
        plan.pop("solid")
    elif failure == "furniture":
        plan["furniture"][0]["box"] = [0.1, 6.1, 3.9, 6.9]
    elif failure == "area":
        case["schedule"][0]["area"] += 1
    elif failure == "size":
        case["schedule"][0]["mindim"] = 4
    elif failure == "seat":
        plan["furniture"].pop(0)
    elif failure == "first":
        case["project"]["layout_site"]["entrance_anchors"][0]["first"] = "brief:Bh:1"
    elif failure == "lobby":
        case["project"]["lobby_min"] = 120
    report = audit(case, plan)
    assert not report["ok"]
    assert report["issues"]
    assert report["feedback"][0]["role"] in ("Analyst", "Topology", "Layout")
    assert not report["routes"]


def test_mandatory_waiting_and_restricted_staff_doors_cannot_be_bypassed():
    case, plan = slab()
    case["project"]["joint_program"] = {"mandatory_halls": ["brief:Ah:1"]}
    result = audit(case, plan)
    assert not result["ok"] and "bypass:brief:Ah:1/brief:A:1" in result["issues"]
    d = next(d for d in plan["doors"] if d["id"] == "D-brief:A:1")
    d["role"] = "staff"
    result = audit(case, plan)
    assert "patient_unreachable:brief:A:1" in result["issues"]
    assert result["metrics"]["patient_count"] == 1
    assert result["metrics"]["staff_count"] == 2
    assert "bypass:brief:Ah:1/brief:A:1" not in result["issues"]


def test_staff_sharing_is_explicit_and_unreachable_destinations_are_not_zero_cost():
    case, plan = slab()
    result = audit(case, plan)
    assert result["metrics"]["staff_m"] > 0
    assert result["metrics"]["delivery_m"] is None
    assert result["metrics"]["shared_staff_entry"] is True
    d = next(d for d in plan["doors"] if d["id"] == "D-brief:A:1")
    d["role"] = "patient"
    assert "staff_unreachable:brief:A:1" in audit(case, plan)["issues"]


def test_external_approach_is_checked_even_if_other_entries_still_work():
    case, plan = slab()
    case["project"]["fixed_objects"] = [dict(id="dam", **rectangle(-3.5, -4, -2.5, 14))]
    result = audit(case, plan)
    assert not result["ok"] and "approach_blocked:D-west" in result["issues"]
    assert not result["routes"]


def test_widening_a_passage_cannot_qualify_as_an_operational_lobby_by_name():
    case, plan = slab()
    report = audit(case, plan)
    assert report["ok"] and report["metrics"]["lobby_m2"] > 80
    assert not report["metrics"]["lobby_usable"]
    assert any(f["issue"] == "arrival_services" for f in report["feedback"])
    assert report["metrics"]["main_first"] == "lobby"
    assert report["metrics"]["traffic_share"] > report["metrics"]["corridor_share"]
    assert report["metrics"]["same_wait"] == 2
    assert report["metrics"]["direct_wait"] == 0
    plan["rooms"][0].update(kind="corridor", name="Grand arrival hall", target=None)
    assert "lobby_area" in audit(case, plan)["issues"]


def test_only_operable_candidates_advance_and_shortest_visit_is_not_the_only_objective():
    from tools.layout12.review import rank

    case, plan = slab()
    valid = audit(case, plan)
    damaged = deepcopy(plan)
    damaged["furniture"].pop(0)
    invalid = audit(case, damaged)
    assert rank([invalid]) == []
    assert rank([invalid, valid]) == [1]
    assert all(v > 0 for v in valid["metrics"]["objectives"].values() if v is not None)
    assert valid["metrics"]["prior_gap"] is None
    case["brief"] = {"use_priors": True}
    assert audit(case, plan)["metrics"]["prior_gap"] > 0
