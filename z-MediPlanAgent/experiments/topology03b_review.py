"""Score released topology from a fixed brief and case rubric, independent of the arm."""

from collections import Counter, defaultdict
from itertools import pairwise, product


def checks(rows):
    return {"passed": sum(row["ok"] for row in rows), "total": len(rows),
            "checks": rows}


def edge_checks(pairs, by_room, edges, *, required, every=True):
    result = []
    for left, right in pairs:
        matches = [(a, b) for a, b in product(by_room[left], by_room[right]) if frozenset((a, b)) in edges]
        if required:
            ok = bool(matches) and (not every or
                 {a for a, _ in matches} == set(by_room[left]) and {b for _, b in matches} == set(by_room[right]))
        else:
            ok = bool(by_room[left] and by_room[right]) and not matches
        result.append({"rooms": [left, right], "expected": "access" if required else "no_direct_access",
                       "matching_instances": matches, "ok": ok})
    return result


def reachable(start, end, neighbours, intermediate):
    queue = [start]
    seen = {start}
    while queue:
        current = queue.pop()
        if current == end:
            return True
        for node in neighbours[current] - seen:
            if node == end or node in intermediate:
                seen.add(node)
                queue.append(node)
    return False


def review(brief, rubric, topology):
    topology = topology or {}
    plan = topology.get("instance_plan") or {}
    instances = topology.get("instances", [])
    nodes = {node["id"]: node for node in topology.get("nodes", [])}
    room_by_instance = {row["id"]: row["room_id"] for row in instances}
    by_room = defaultdict(list)
    for row in instances:
        by_room[row["room_id"]].append(row["id"])
    edges = {frozenset((row["from_id"], row["to_id"])) for row in plan.get("relations", [])
             if row["kind"] == "access"}
    neighbours = defaultdict(set)
    for a, b in edges:
        neighbours[a].add(b)
        neighbours[b].add(a)

    counts = Counter(row["room_id"] for row in instances)
    function_rows = [{"room": row["id"], "expected": row["count"]["value"], "actual": counts[row["id"]],
                      "ok": counts[row["id"]] == row["count"]["value"] and
                      all(nodes[item["node_id"]]["group_id"] == row["group_id"]
                          for item in instances if item["room_id"] == row["id"])}
                     for row in brief["rooms"]]
    hard = edge_checks(rubric["access"], by_room, edges, required=True)
    hard += edge_checks(rubric["separate"], by_room, edges, required=False)
    professional = edge_checks(rubric["relations"], by_room, edges, required=True)
    professional += edge_checks(rubric["professional_avoid"], by_room, edges, required=False)
    routes = {row["id"]: row["kind"] for row in topology.get("circulation", [])}
    circulation = defaultdict(list)
    for row in plan.get("circulation", []):
        route = row["route"]
        if all(frozenset(pair) in edges for pair in pairwise(route)):
            circulation[routes[row["flow_id"]]].append(route)

    flow_rows = []
    for label, kind, expected, _ in rubric["flows"]:
        matches = [route for route in circulation[kind] if [room_by_instance[key] for key in route] == list(expected)]
        # Touch every prescribed terminal instance. Intermediate rooms in these cases are singletons.
        expected_ends = set(by_room[expected[0]] if kind == "soiled_material" else by_room[expected[-1]])
        actual_ends = {route[0] if kind == "soiled_material" else route[-1] for route in matches}
        flow_rows.append({"id": label, "expected_rooms": expected, "missing_terminal_ids": sorted(expected_ends - actual_ends),
                          "matching_routes": matches, "ok": bool(actual_ends) and actual_ends == expected_ends})

    entrance_rows = []
    support_rules = {"staff_entry": "staff_entry", "staff_hall": "staff_entry", "nurse": "staff_entry",
                     "clean": "staff_entry", "soiled": "service_entry", "service_hall": "service_entry",
                     "service_entry": "service_entry"}
    multi_entry = any(row["id"] == "staff_entry" for row in brief["rooms"])
    roles = {row["id"]: support_rules.get(row["id"], "entry") if multi_entry else "entry"
             for row in brief["rooms"]}
    for row in brief["rooms"]:
        room = row["id"]
        entrance = roles[room]
        allowed_ids = {key for key, role in roles.items() if role == entrance}
        transit = {item["id"] for item in instances if item["room_id"] in allowed_ids and
                   item["semantics"]["type"] in {"corridor", "hall", "entrance"}}
        for index in range(row["count"]["value"]):
            target = by_room[room][index] if index < len(by_room[room]) else None
            ok = target is not None and any(reachable(start, target, neighbours, transit) for start in by_room[entrance])
            entrance_rows.append({"room": room, "instance": target, "designated_entrance_room": entrance, "ok": ok})

    active_nodes = {row["id"]: row["node_id"] for row in instances}
    realized = {frozenset(active_nodes[key] for key in pair) for pair in edges}
    instance_rows = [{"concept_relation": row["id"], "ok": frozenset((row["from_id"], row["to_id"])) in realized}
                     for row in topology.get("relations", []) if row["kind"] == "access"]
    instance_rows += [{"instance": row["id"], "ok": bool(neighbours[row["id"]])} for row in instances]
    instance_rows += [{"instance_plan_present": bool(plan), "ok": bool(plan)}]
    readiness = topology.get("geometry_readiness") or {"status": "blocked", "blockers": []}
    return {"function": checks(function_rows), "hard": checks(hard), "professional": checks(professional),
            "entry": checks(entrance_rows), "flows": checks(flow_rows), "instance": checks(instance_rows),
            "geometry": readiness, "professional_geometry_ready": readiness["status"] == "ready" and
            all(row["ok"] for row in function_rows + hard + entrance_rows + flow_rows)}
