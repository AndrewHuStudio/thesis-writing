"""Expand topology nodes while carrying forward the identity of existing spaces."""

from collections import defaultdict, deque

from core.tools import SHORT_TEXT, ToolError, object_schema
from tools.design_brief import COUNT, IDENTIFIER, entries
from tools.topology_semantics import SEMANTICS


OWNER_PATTERN = r"^(brief|topology):[A-Za-z][A-Za-z0-9_-]{0,39}$"
INSTANCE_PATTERN = r"^(brief|topology):[A-Za-z][A-Za-z0-9_-]{0,39}:[1-9][0-9]*$"
MAX_INSTANCES = 20_000
INSTANCE = object_schema(
    id={"type": "string", "pattern": INSTANCE_PATTERN},
    node_id=IDENTIFIER, room_id={"anyOf": [IDENTIFIER, {"type": "null"}]}, group_id=IDENTIFIER,
    name=SHORT_TEXT, semantics=SEMANTICS,
)
INSTANCE_FIELDS = {
    "instances": entries(INSTANCE),
    "instance_sequences": {"type": "object", "propertyNames": {"pattern": OWNER_PATTERN},
                           "additionalProperties": COUNT},
}


def owner(room_id, node_id):
    return f"brief:{room_id}" if room_id is not None else f"topology:{node_id}"


def ordinal(identifier):
    return int(identifier.rsplit(":", 1)[1])


def expand_instances(nodes, previous):
    """Allocate per room row (or supplemental node) and prioritize prior node membership."""
    quantity = sum(node["quantity"] or 0 for node in nodes)
    if quantity > MAX_INSTANCES:
        raise ToolError("too_many_instances", f"One topology supports at most {MAX_INSTANCES} space instances")
    families = defaultdict(list)
    for node in nodes:
        if node["quantity"] is not None:
            families[owner(node["room_id"], node["id"])].append(node)
    sequences = dict(previous.get("instance_sequences", {}))
    existing = defaultdict(list)
    for instance in sorted(previous.get("instances", []), key=lambda row: ordinal(row["id"])):
        existing[owner(instance["room_id"], instance["node_id"])].append(instance)

    instances = []
    for key, slots in sorted(families.items()):
        instances.extend(assign_family(key, sorted(slots, key=lambda node: node["id"]), existing[key], sequences))
    return {"instances": instances, "instance_sequences": sequences}


def assign_family(key, nodes, existing, sequences):
    allocations = {node["id"]: [] for node in nodes}
    capacity = {node["id"]: int(node["quantity"]) for node in nodes}
    available = deque()
    for instance in existing:
        node_id = instance["node_id"]
        if node_id in capacity and len(allocations[node_id]) < capacity[node_id]:
            allocations[node_id].append(instance["id"])
        else:
            available.append(instance["id"])
    for node in nodes:
        node_id = node["id"]
        assigned = allocations[node_id]
        while len(assigned) < capacity[node_id]:
            if available:
                assigned.append(available.popleft())
            else:
                sequences[key] = sequences.get(key, 0) + 1
                assigned.append(f"{key}:{sequences[key]}")
        attributes = {field: node[field] for field in ("room_id", "group_id", "name", "semantics")}
        yield from (attributes | {"id": identifier, "node_id": node_id} for identifier in sorted(assigned, key=ordinal))


def validate_instances(value):
    instances, sequences = value["instances"], value["instance_sequences"]
    seen = set()
    for row in instances:
        identifier = row["id"]
        family, _ = identifier.rsplit(":", 1)
        if (identifier in seen or family != owner(row["room_id"], row["node_id"])
                or ordinal(identifier) > sequences.get(family, 0)):
            raise ToolError("invalid_topology", f"Invalid space identity {identifier!r}")
        seen.add(identifier)
    if instances != expand_instances(value["nodes"], value)["instances"]:
        raise ToolError("invalid_topology", "Space instance mappings disagree with the topology nodes")
