"""Check explicit, project-specific entrance service areas."""

from collections import defaultdict

from core.tools import ToolError, object_schema
from tools.design_brief import IDENTIFIER, entries
from tools.topology_connectivity import access_neighbours


ENTRANCE_ASSIGNMENTS = "entrance_assignments"
IDS = entries(IDENTIFIER) | {"uniqueItems": True}
ASSIGNMENTS = entries(object_schema(
    id=IDENTIFIER,
    entrance_node_ids=IDS | {"minItems": 1, "description": "Alternative designated entrance nodes."},
    target_node_ids=IDS | {"minItems": 1, "description": "Nodes whose every instance must be reachable."},
    transit_node_ids=IDS | {"description": "Allowed intermediate nodes only; use [] for direct access."},
    basis_ids=IDS | {"minItems": 1},
))


def validate_assignments(assignments, nodes):
    entrances = {key for key, row in nodes.items() if row["semantics"]["type"] == "entrance"}
    for row in assignments:
        origins = set(row["entrance_node_ids"])
        other = set(row["target_node_ids"]) | set(row["transit_node_ids"])
        if origins - entrances or other - nodes.keys() or other & entrances:
            raise ToolError("invalid_topology",
                            "Entrance assignments need active entrance origins and active non-entrance targets and transit nodes",
                            affected_entities=(row["id"],))
    return entrances


def entrance_blockers(assignments, entrances, nodes, instances, relations):
    covered = {node for row in assignments for node in row["target_node_ids"]}
    # A permitted circulation node is not itself a service destination.
    covered.update(key for row in assignments for key in row["transit_node_ids"]
                   if nodes[key]["room_id"] is None and nodes[key]["semantics"]["type"] in ("corridor", "hall"))
    if len(entrances) > 1 or sum(row["node_id"] in entrances for row in instances) > 1:
        if missing := sorted(nodes.keys() - (covered | entrances)):
            yield {"code": "unassigned_entrance_targets", "affected_ids": missing}
    if relations is None or not assignments:
        return
    by_node = defaultdict(set)
    for row in instances:
        by_node[row["node_id"]].add(row["id"])
    neighbours = access_neighbours(instances, relations)
    for row in assignments:
        origins = set().union(*(by_node[key] for key in row["entrance_node_ids"]))
        transit = set().union(*(by_node[key] for key in row["transit_node_ids"]))
        targets = set().union(*(by_node[key] for key in row["target_node_ids"]))
        visited = origins.copy()
        queue = list(origins)
        while queue:
            next_ids = neighbours[queue.pop()] - visited
            visited.update(next_ids)
            queue.extend(next_ids & transit)
        if unreachable := sorted(targets - visited):
            yield {"code": "unreachable_from_designated_entrance", "affected_ids": [row["id"], *unreachable]}
