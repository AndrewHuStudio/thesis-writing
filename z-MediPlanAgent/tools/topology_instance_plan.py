"""Validate explicit instance relationships and report readiness for Layout."""

from collections import defaultdict
from itertools import pairwise

from core.tools import SHORT_TEXT, ToolError, object_schema
from tools.design_brief import IDENTIFIER, entries
from tools.space_instances import INSTANCE_PATTERN
from tools.topology_connectivity import access_connectivity, connectivity_schema
from tools.topology_entrances import ENTRANCE_ASSIGNMENTS, entrance_blockers, validate_assignments


INSTANCE_ID = {"type": "string", "pattern": INSTANCE_PATTERN}
INSTANCE_ROUTE = entries(INSTANCE_ID, 2) | {"uniqueItems": True}
INSTANCE_PLAN = object_schema(
    relations=entries(object_schema(from_id=INSTANCE_ID, to_id=INSTANCE_ID,
                                    kind={"enum": ["access", "separate"]})),
    circulation=entries(object_schema(flow_id=IDENTIFIER, route=INSTANCE_ROUTE)),
    via=entries(object_schema(relation_id=IDENTIFIER, route=INSTANCE_ROUTE)),
    blocking_questions=entries(SHORT_TEXT),
)
READINESS_FIELDS = {
    "instance_plan": {"anyOf": [INSTANCE_PLAN, {"type": "null"}]},
    "instance_connectivity": {"anyOf": [connectivity_schema(INSTANCE_ID), {"type": "null"}]},
    "geometry_readiness": object_schema(
        status={"enum": ["ready", "blocked"]},
        blockers=entries(object_schema(code=SHORT_TEXT, affected_ids=entries(SHORT_TEXT))),
    ),
}


def missing_routes(routes, concept_routes, reference, instances, access):
    realized, seen = set(), set()
    for row in routes:
        source, route = row[reference], row["route"]
        if (source not in concept_routes or set(route) - instances.keys()
                or [instances[key]["node_id"] for key in route] != concept_routes[source]
                or any(frozenset(pair) not in access for pair in pairwise(route))):
            raise ToolError("invalid_topology", "Instance route must realize its conceptual path using explicit access",
                            affected_entities=(source,))
        identity = (source, tuple(route))
        if identity in seen:
            raise ToolError("invalid_topology", "Duplicate instance route", affected_entities=(source,))
        seen.add(identity)
        realized.add(source)
    return sorted(concept_routes.keys() - realized)


def uncovered_flow_endpoints(routes, flows, instances):
    by_node = defaultdict(set)
    endpoints = defaultdict(lambda: (set(), set()))
    for instance in instances.values():
        by_node[instance["node_id"]].add(instance["id"])
    for row in routes:
        starts, ends = endpoints[row["flow_id"]]
        starts.add(row["route"][0])
        ends.add(row["route"][-1])
    for flow_id, (starts, ends) in endpoints.items():
        route = flows[flow_id]
        if missing := sorted((by_node[route[0]] - starts) | (by_node[route[-1]] - ends)):
            yield {"code": "incomplete_circulation_coverage", "affected_ids": [flow_id, *missing]}


def check_instance_plan(topology, confirmed_access_violations):
    blockers = []
    unresolved = sorted(row["id"] for row in topology["nodes"] if row["quantity"] is None)
    if unresolved:
        blockers.append({"code": "unresolved_quantities", "affected_ids": unresolved})
    plan = topology["instance_plan"]
    if ENTRANCE_ASSIGNMENTS in topology:
        assignments = topology[ENTRANCE_ASSIGNMENTS]
        nodes = {row["id"]: row for row in topology["nodes"]}
        entrances = validate_assignments(assignments, nodes)
    if plan is None:
        blockers.append({"code": "missing_instance_plan", "affected_ids": []})
        if ENTRANCE_ASSIGNMENTS in topology:
            blockers.extend(entrance_blockers(assignments, entrances, nodes, topology["instances"], None))
        return None, {"status": "blocked", "blockers": blockers}

    instances = {row["id"]: row for row in topology["instances"]}
    concept_access = {}
    concept_separation = set()
    for row in topology["relations"]:
        pair = frozenset((row["from_id"], row["to_id"]))
        if row["kind"] == "access":
            concept_access[pair] = row["id"]
        elif row["kind"] == "separate":
            concept_separation.add(pair)

    access, separate, realized = set(), set(), set()
    for row in plan["relations"]:
        start, end = row["from_id"], row["to_id"]
        if start == end or start not in instances or end not in instances:
            raise ToolError("invalid_topology", "Instance relations need distinct active endpoints",
                            affected_entities=(start, end))
        pair = frozenset((start, end))
        if pair in access or pair in separate:
            raise ToolError("invalid_topology", "Duplicate or conflicting instance relation",
                            affected_entities=(start, end))
        if row["kind"] == "separate":
            separate.add(pair)
            continue
        concept_pair = frozenset((instances[start]["node_id"], instances[end]["node_id"]))
        if concept_pair in concept_separation or (len(concept_pair) == 2 and concept_pair not in concept_access):
            raise ToolError("invalid_topology", "Instance access must agree with conceptual access and separation",
                            affected_entities=(start, end))
        access.add(pair)
        realized.add(concept_pair)

    missing_edges = sorted(concept_access[pair] for pair in concept_access.keys() - realized)
    if missing_edges:
        blockers.append({"code": "unrealized_concept_access", "affected_ids": missing_edges})
    for kind, start, end in confirmed_access_violations(instances, access):
        if kind == "separate":
            raise ToolError("invalid_topology", "Instance access conflicts with confirmed brief separation",
                            affected_entities=(start, end))
        blockers.append({"code": "unmet_confirmed_direct_access", "affected_ids": [start, end]})

    flows = {row["id"]: row["route"] for row in topology["circulation"]}
    via = {row["id"]: [row["from_id"], *row["via_ids"], row["to_id"]]
           for row in topology["relations"] if row["kind"] == "via"}
    if missing_flows := missing_routes(plan["circulation"], flows, "flow_id", instances, access):
        blockers.append({"code": "unrealized_circulation", "affected_ids": missing_flows})
    if missing_via := missing_routes(plan["via"], via, "relation_id", instances, access):
        blockers.append({"code": "unrealized_via", "affected_ids": missing_via})
    if ENTRANCE_ASSIGNMENTS in topology:
        blockers.extend(uncovered_flow_endpoints(plan["circulation"], flows, instances))
        blockers.extend(entrance_blockers(assignments, entrances, nodes, topology["instances"], plan["relations"]))

    connectivity = access_connectivity(topology["instances"], plan["relations"])
    if not connectivity["entrance_node_ids"]:
        blockers.append({"code": "missing_entrance", "affected_ids": []})
    elif unreachable := connectivity["unreachable_node_ids"]:
        blockers.append({"code": "unreachable_instances", "affected_ids": unreachable})
    if plan["blocking_questions"]:
        blockers.append({"code": "open_generation_questions", "affected_ids": []})
    return connectivity, {"status": "blocked" if blockers else "ready", "blockers": blockers}
