"""Protect the independent review against false-positive geometry handoffs."""

from collections import defaultdict
from itertools import product

from experiments.topology03b_cases import CASE_DEFINITIONS, case_input
from experiments.topology03b_review import review


def reference_plan(case_id):
    case = CASE_DEFINITIONS[case_id]
    brief, _, rubric = case_input(case)
    by_room = defaultdict(list)
    nodes = []
    instances = []
    for room, _, group, kind, _, _, count, _ in case["spaces"]:
        nodes.append({"id": room, "group_id": group})
        for index in range(1, count + 1):
            identifier = f"brief:{room}:{index}"
            by_room[room].append(identifier)
            instances.append({"id": identifier, "node_id": room, "room_id": room, "semantics": {"type": kind}})
    pairs = {*rubric["access"], *rubric["relations"]}
    concept_flows, instance_flows = [], []
    for identifier, kind, rooms, _ in rubric["flows"]:
        pairs.update(zip(rooms, rooms[1:]))
        concept_flows.append({"id": identifier, "kind": kind})
        instance_flows.extend({"flow_id": identifier, "route": list(route)}
                              for route in product(*(by_room[room] for room in rooms)))
    edges = [{"from_id": start, "to_id": end, "kind": "access"}
             for first, last in sorted(pairs) for start, end in product(by_room[first], by_room[last])]
    topology = {"nodes": nodes, "instances": instances, "circulation": concept_flows,
                "instance_plan": {"relations": edges, "circulation": instance_flows},
                "geometry_readiness": {"status": "ready", "blockers": []}}
    return brief, rubric, topology


def test_geometry_requires_circulation_for_each_consultation_instance():
    brief, rubric, topology = reference_plan("primary")
    assert review(brief, rubric, topology)["professional_geometry_ready"]
    topology["instance_plan"]["circulation"] = [
        row for row in topology["instance_plan"]["circulation"] if row["route"][-1] != "brief:exam:2"]

    result = review(brief, rubric, topology)
    assert result["geometry"]["status"] == "ready"
    assert result["entry"]["passed"] == result["entry"]["total"]
    assert not result["professional_geometry_ready"]
    assert result["flows"]["checks"][0]["missing_terminal_ids"] == ["brief:exam:2"]


def test_access_through_the_wrong_entrance_does_not_pass():
    brief, rubric, topology = reference_plan("multi")
    assert review(brief, rubric, topology)["professional_geometry_ready"]
    edges = topology["instance_plan"]["relations"]
    for row in edges:
        if row["from_id"] == "brief:staff_entry:1" and row["to_id"] == "brief:staff_hall:1":
            row["from_id"] = "brief:entry:1"

    result = review(brief, rubric, topology)
    assert result["geometry"]["status"] == "ready"
    assert not result["professional_geometry_ready"]
    assert {row["room"] for row in result["entry"]["checks"] if not row["ok"]} == {"staff_hall", "nurse", "clean"}
