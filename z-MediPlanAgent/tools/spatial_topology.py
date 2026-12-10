"""Define and validate the shared pre-geometric spatial topology artifact."""

from collections import defaultdict
from functools import partial
from itertools import pairwise

from core.artifacts import Artifact, validate_value
from core.tools import REVISION, SHORT_TEXT, ToolError, object_schema
from tools.design_brief import BRIEF_KEY, COUNT, DESIGN_BRIEF, IDENTIFIER, by_id, entries, knowledge_backed
from tools.space_instances import INSTANCE_FIELDS, validate_instances
from tools.topology_connectivity import CONNECTIVITY, access_connectivity
from tools.topology_entrances import ASSIGNMENTS, ENTRANCE_ASSIGNMENTS
from tools.topology_instance_plan import READINESS_FIELDS, check_instance_plan
from tools.topology_semantics import SEMANTICS, TAXONOMY_VERSION, read_taxonomy


TOPOLOGY_KEY = "spatial_topology"
SCHEMA_VERSION = 4
PLAN_SCHEMA_VERSIONS = (3, SCHEMA_VERSION)
INSTANCE_SCHEMA_VERSIONS = (2, *PLAN_SCHEMA_VERSIONS)
SUPPORTED_VERSIONS = (1, *INSTANCE_SCHEMA_VERSIONS)
CONFIRMED = {"user_confirmed", "project_record"}
TOPOLOGY_REQUIREMENTS = {"access", "circulation", "relationship"}
IDS = entries(IDENTIFIER) | {"uniqueItems": True}
BASIS_IDS = IDS | {"minItems": 1}
NODE = object_schema(
    id=IDENTIFIER, name=SHORT_TEXT, group_id=IDENTIFIER,
    room_id={"anyOf": [IDENTIFIER, {"type": "null"}],
             "description": "Formal brief room ID; null for a supplementary space."},
    quantity=COUNT | {"type": ["integer", "null"],
                      "description": "Room instances represented. Null preserves an unresolved quantity."},
    semantics=SEMANTICS, basis_ids=BASIS_IDS,
)
GROUP = object_schema(id=IDENTIFIER, name=SHORT_TEXT, basis_ids=BASIS_IDS)
RELATION = object_schema(
    id=IDENTIFIER, from_id=IDENTIFIER, to_id=IDENTIFIER,
    kind={"enum": ["access", "adjacent", "near", "via", "separate"]},
    via_ids=IDS | {"description": "Ordered intermediate node IDs for via; empty for other relations."},
    basis_ids=BASIS_IDS,
)
FLOW = object_schema(
    id=IDENTIFIER, kind={"enum": ["patient", "staff", "clean_supply", "soiled_material", "emergency", "other"]},
    description=SHORT_TEXT, route=IDS | {"minItems": 2, "description": "Ordered nodes connected by access."},
    basis_ids=BASIS_IDS,
)
CONSTRAINT = object_schema(
    id=IDENTIFIER, kind={"enum": ["access", "circulation", "separation", "adjacency", "site", "other"]},
    priority={"enum": ["hard", "preferred", "provisional"]},
    entity_ids=IDS, description=SHORT_TEXT, applies_when=SHORT_TEXT, basis_ids=BASIS_IDS,
)
BASIS = knowledge_backed(object_schema(
    id=IDENTIFIER,
    kind={"enum": ["brief_room", "brief_requirement", "brief_relationship", "professional_evidence",
                   "design_judgment", "assumption"]},
    reference={"type": ["string", "null"], "minLength": 1, "maxLength": 512, "pattern": r"\S",
               "description": "Brief room/requirement ID, brief from_id:to_id:relation, "
                              "or a locatable professional source (document and clause/page)."},
    statement=SHORT_TEXT,
))
COLLECTIONS = {
    "nodes": entries(NODE, 1), "groups": entries(GROUP, 1), "relations": entries(RELATION),
    "circulation": entries(FLOW), "constraints": entries(CONSTRAINT), "basis": entries(BASIS, 1),
    ENTRANCE_ASSIGNMENTS: ASSIGNMENTS,
}
FIELDS = {"summary": SHORT_TEXT, **COLLECTIONS, "open_questions": entries(SHORT_TEXT)}
GENERATED_FIELDS = INSTANCE_FIELDS | {"connectivity": CONNECTIVITY}
TOPOLOGY_SCHEMA = object_schema(
    schema_version={"enum": list(SUPPORTED_VERSIONS)}, taxonomy_version={"const": TAXONOMY_VERSION},
    brief_revision=REVISION | {"minimum": 1}, **FIELDS, **GENERATED_FIELDS, **READINESS_FIELDS,
) | {
    "required": ["schema_version", "taxonomy_version", "brief_revision",
                 *(key for key in FIELDS if key != ENTRANCE_ASSIGNMENTS)],
    "allOf": [
        {"if": {"properties": {"schema_version": {"enum": list(INSTANCE_SCHEMA_VERSIONS)}}},
         "then": {"required": list(GENERATED_FIELDS)}},
        {"if": {"properties": {"schema_version": {"enum": list(PLAN_SCHEMA_VERSIONS)}}},
         "then": {"required": list(READINESS_FIELDS)},
         "else": {"not": {"anyOf": [{"required": [key]} for key in READINESS_FIELDS]}}},
        {"if": {"properties": {"schema_version": {"const": SCHEMA_VERSION}}},
         "then": {"required": [ENTRANCE_ASSIGNMENTS]},
         "else": {"not": {"required": [ENTRANCE_ASSIGNMENTS]}}},
    ],
}


def source_brief(read, expected):
    actual, brief = read([BRIEF_KEY])[BRIEF_KEY]
    if not actual:
        raise ToolError("missing_brief", "Publish a formal design_brief before designing the topology")
    if actual != expected:
        raise ToolError("stale_dependency", f"Use current formal design_brief revision {actual}")
    validate_value(BRIEF_KEY, DESIGN_BRIEF, brief, read)
    if brief["project_revision"] is not None and brief["project_revision"] != read(["project"])["project"][0]:
        raise ToolError("stale_dependency", "The project changed; revalidate and publish the formal brief first")
    return brief


def reject(message, *entity_ids):
    raise ToolError("invalid_topology", message, affected_entities=entity_ids)


def index_entities(value):
    indices = {key: by_id(value.get(key, [])) for key in COLLECTIONS}
    used = set()
    for collection in indices.values():
        if overlap := used & collection.keys():
            reject("Topology IDs must be distinct across collections", *sorted(overlap)[:20])
        used.update(collection)
    for key, collection in indices.items():
        if key == "basis":
            continue
        for row in collection.values():
            if set(row["basis_ids"]) - indices["basis"].keys():
                reject("Unknown design basis ID", row["id"])
    return indices


def check_nodes(nodes, groups, brief_rooms):
    vocabulary = read_taxonomy({})["fields"]
    placements = defaultdict(list)
    empty_groups = set(groups)
    for node in nodes.values():
        node_id, room_id, group_id = node["id"], node["room_id"], node["group_id"]
        if group_id not in groups:
            reject("A node must reference an existing functional group", node_id)
        empty_groups.discard(group_id)
        if room_id is not None:
            if room_id not in brief_rooms:
                reject("Unknown formal brief room ID", node_id, room_id)
            placements[room_id].append(node)
        for field, code in node["semantics"].items():
            if code != "unknown" and code not in vocabulary[field]:
                reject(f"Unknown taxonomy {field} code {code!r}", node_id)
        semantic = node["semantics"]
        if semantic["known"] == "confirmed" and semantic["type"] == "unknown":
            reject("A confirmed use needs a known taxonomy type", node_id)
    if empty_groups:
        reject("A functional group must contain a space node", *sorted(empty_groups)[:20])
    for room_id, room in brief_rooms.items():
        expected = room["count"]["value"]
        quantities = [node["quantity"] for node in placements[room_id]]
        if expected is None:
            valid = quantities == [None]
        else:
            valid = bool(quantities) and None not in quantities and sum(quantities) == expected
        if not valid:
            reject(f"Preserve the formal quantity for room {room_id} ({expected})", room_id)
    return placements


def check_network(indices):
    nodes = indices["nodes"]
    pairs = defaultdict(set)
    for row in indices["relations"].values():
        edge = row["id"]
        start, end, kind, via = row["from_id"], row["to_id"], row["kind"], row["via_ids"]
        if start == end or {start, end, *via} - nodes.keys() or start in via or end in via:
            reject("Relationship endpoints and intermediate nodes must be distinct existing nodes", edge)
        pair = frozenset((start, end))
        if pair in pairs[kind]:
            reject("Duplicate symmetric relationship", edge)
        pairs[kind].add(pair)
        if bool(via) != (kind == "via"):
            reject("Only a via relationship has intermediate nodes and it needs at least one", edge)
    if conflicts := pairs["access"] & pairs["separate"]:
        reject("Direct access conflicts with required separation of the same pair",
               *sorted(set().union(*conflicts))[:20])
    for row in indices["relations"].values():
        if row["kind"] == "via":
            check_route([row["from_id"], *row["via_ids"], row["to_id"]], pairs["access"], row["id"])
    for row in indices["circulation"].values():
        check_route(row["route"], pairs["access"], row["id"])
    return pairs["access"]


def check_route(route, access, identifier):
    if any(frozenset(pair) not in access for pair in pairwise(route)):
        reject("Each consecutive pair in a route needs a direct access edge", identifier)


def brief_relation_key(row):
    return ":".join(row[field] for field in ("from_id", "to_id", "relation"))


def check_basis_and_constraints(indices, brief, brief_rooms):
    requirements = by_id(brief["requirements"])
    relationships = {brief_relation_key(row): row for row in brief["relationships"]}
    sources = {"brief_room": brief_rooms, "brief_requirement": requirements,
               "brief_relationship": relationships}
    hard_sources, hard_requirements = set(), set()
    for basis_id, basis in indices["basis"].items():
        kind, reference = basis["kind"], basis["reference"]
        if kind in sources and reference not in sources[kind]:
            reject(f"Unknown {kind} reference {reference!r} in the cited brief", basis_id)
        if kind == "professional_evidence" and not reference:
            reject("Professional evidence needs a locatable reference", basis_id)
        if (kind == "professional_evidence"
                or kind == "brief_requirement" and requirements[reference]["priority"] == "required"
                or kind == "brief_relationship" and relationships[reference]["status"] in CONFIRMED):
            hard_sources.add(basis_id)
    targets = set().union(*(indices[key].keys() for key in
                            ("nodes", "groups", "relations", "circulation", ENTRANCE_ASSIGNMENTS)))
    for constraint in indices["constraints"].values():
        if set(constraint["entity_ids"]) - targets:
            reject("Unknown entity in the professional constraint", constraint["id"])
        if constraint["priority"] == "hard":
            if not hard_sources.intersection(constraint["basis_ids"]):
                reject("A hard constraint needs a confirmed requirement, relationship or locatable professional source",
                       constraint["id"])
            hard_requirements.update(indices["basis"][key]["reference"] for key in constraint["basis_ids"]
                                     if indices["basis"][key]["kind"] == "brief_requirement")
    missing = {key for key, row in requirements.items()
               if row["priority"] == "required" and row["kind"] in TOPOLOGY_REQUIREMENTS} - hard_requirements
    if missing:
        reject("Cite each required access, circulation or relationship condition in a hard constraint "
               "using its brief_requirement ID", *sorted(missing)[:20])


def confirmed_access_violations(brief, placements, access):
    brief_entities = {group["id"]: set() for group in brief["groups"]}
    brief_entities.update({room_id: {row["id"] for row in rows} for room_id, rows in placements.items()})
    for room in brief["rooms"]:
        brief_entities[room["group_id"]].update(brief_entities[room["id"]])
    for row in brief["relationships"]:
        kind = row["relation"]
        if row["status"] not in CONFIRMED or kind not in {"direct_access", "separate"}:
            continue
        start, end = row["from_id"], row["to_id"]
        from_nodes, to_nodes = brief_entities[start], brief_entities[end]
        shared = from_nodes & to_nodes
        links = [pair for pair in access if pair & from_nodes and pair & to_nodes and not pair <= shared]
        connected = set().union(*links)
        if kind == "direct_access":
            valid = bool(links) and all(key not in placements or brief_entities[key] <= connected
                                        for key in (start, end))
        else:
            valid = not links
        if not valid:
            yield kind, start, end


def instance_access_violations(brief, instances, access):
    placements = {room["id"]: [] for room in brief["rooms"]}
    for row in instances.values():
        if row["room_id"] in placements:
            placements[row["room_id"]].append(row)
    yield from confirmed_access_violations(brief, placements, access)


def missing_circulation_requirements(topology, brief):
    requirements = {row["id"] for row in brief["requirements"]
                    if row["kind"] == "circulation" and row["priority"] == "required"}
    if not requirements:
        return []
    flows = by_id(topology["circulation"])
    cited = {key for flow in flows.values() for key in flow["basis_ids"]}
    cited.update(key for row in topology["constraints"] if row["priority"] == "hard"
                 and flows.keys() & set(row["entity_ids"]) for key in row["basis_ids"])
    mapped = {row["reference"] for row in topology["basis"]
              if row["kind"] == "brief_requirement" and row["id"] in cited}
    return sorted(requirements - mapped)


def instance_handoff(topology, brief):
    connectivity, readiness = check_instance_plan(topology, partial(instance_access_violations, brief))
    if ENTRANCE_ASSIGNMENTS in topology and (requirements := missing_circulation_requirements(topology, brief)):
        readiness["status"] = "blocked"
        readiness["blockers"].append({"code": "unmapped_required_circulation", "affected_ids": requirements})
    return {"instance_connectivity": connectivity, "geometry_readiness": readiness}


def validate_topology(value, read):
    brief = source_brief(read, value["brief_revision"])
    indices = index_entities(value)
    rooms = by_id(brief["rooms"])
    placements = check_nodes(indices["nodes"], indices["groups"], rooms)
    access = check_network(indices)
    check_basis_and_constraints(indices, brief, rooms)
    for kind, start, end in confirmed_access_violations(brief, placements, access):
        reject(f"Topology conflicts with the confirmed brief relationship {kind}", start, end)
    if value["schema_version"] in INSTANCE_SCHEMA_VERSIONS:
        validate_instances(value)
        if value["connectivity"] != access_connectivity(value["nodes"], value["relations"]):
            reject("Connectivity report disagrees with the topology relations")
    if value["schema_version"] in PLAN_SCHEMA_VERSIONS:
        if any(value[key] != result for key, result in instance_handoff(value, brief).items()):
            reject("Geometry readiness or instance connectivity disagrees with the instance plan")


SPATIAL_TOPOLOGY = Artifact(TOPOLOGY_SCHEMA, validate_topology, lambda value: [(BRIEF_KEY, value["brief_revision"])])
