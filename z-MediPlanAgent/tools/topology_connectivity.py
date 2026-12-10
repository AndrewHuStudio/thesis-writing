"""Report undirected connectivity from explicit access edges."""

from core.tools import object_schema
from tools.design_brief import IDENTIFIER, entries


def connectivity_schema(identifier, minimum_components=0):
    ids = entries(identifier)
    return object_schema(components=entries(ids, minimum_components), isolated_node_ids=ids, entrance_node_ids=ids,
                         unreachable_node_ids={"anyOf": [ids, {"type": "null"}]})


CONNECTIVITY = connectivity_schema(IDENTIFIER, minimum_components=1)


def access_neighbours(nodes, relations):
    neighbours = {node["id"]: set() for node in nodes}
    for relation in relations:
        if relation["kind"] == "access":
            start, end = relation["from_id"], relation["to_id"]
            if start in neighbours and end in neighbours:
                neighbours[start].add(end)
                neighbours[end].add(start)
    return neighbours


def access_connectivity(nodes, relations):
    neighbours = access_neighbours(nodes, relations)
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
