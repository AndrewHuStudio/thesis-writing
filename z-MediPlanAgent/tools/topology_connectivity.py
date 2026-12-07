"""Report undirected access connectivity at the concept node level."""

from core.tools import object_schema
from tools.design_brief import IDENTIFIER, entries


NODE_IDS = entries(IDENTIFIER)
CONNECTIVITY = object_schema(
    components=entries(NODE_IDS, 1),
    isolated_node_ids=NODE_IDS, entrance_node_ids=NODE_IDS,
    unreachable_node_ids={"anyOf": [NODE_IDS, {"type": "null"}]},
)


def access_connectivity(nodes, relations):
    neighbours = {node["id"]: set() for node in nodes}
    for relation in relations:
        if relation["kind"] == "access":
            start, end = relation["from_id"], relation["to_id"]
            if start in neighbours and end in neighbours:
                neighbours[start].add(end)
                neighbours[end].add(start)
    entrances = {node["id"] for node in nodes if node["semantics"]["type"] == "entrance"}
    pending = set(neighbours)
    components, unreachable = [], []
    for root in sorted(neighbours):
        if root not in pending:
            continue
        component = {root}
        pending.remove(root)
        queue = [root]
        while queue:
            node = queue.pop()
            next_nodes = neighbours[node] & pending
            pending.difference_update(next_nodes)
            component.update(next_nodes)
            queue.extend(next_nodes)
        components.append(sorted(component))
        if component.isdisjoint(entrances):
            unreachable.extend(component)
    return {
        "components": components,
        "isolated_node_ids": sorted(node for node, adjacent in neighbours.items() if not adjacent),
        "entrance_node_ids": sorted(entrances),
        "unreachable_node_ids": sorted(unreachable) if entrances else None,
    }
