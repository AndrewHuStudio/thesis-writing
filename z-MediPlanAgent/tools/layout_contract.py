"""Formal handoff and geometry contract. Independent checks bind the bare layout."""

from math import isfinite

from core.artifacts import Artifact, validate_value
from core.tools import REVISION, SHORT_TEXT, ToolError, object_schema
from tools.design_brief import BRIEF_KEY, IDENTIFIER, entries
from tools.space_instances import INSTANCE_PATTERN
from tools.spatial_topology import SPATIAL_TOPOLOGY, TOPOLOGY_KEY


LAYOUT_KEY = "floor_layout"
HANDOFF_TOPOLOGY_SCHEMA_VERSION = 4
PROJECT_KEY = "project"
SOURCE_KEYS = (BRIEF_KEY, TOPOLOGY_KEY)
CURRENT_KEYS = (*SOURCE_KEYS, PROJECT_KEY)
POSITIVE_REVISION = REVISION | {"minimum": 1}
INSTANCE_ID = {"type": "string", "pattern": INSTANCE_PATTERN}
POINT = entries({"type": "number"}, 2) | {"maxItems": 2}
RING = entries(POINT, 3) | {"uniqueItems": True}
POLYGON = object_schema(exterior=RING, holes=entries(RING))
ORIGIN = object_schema(kind={"enum": ["user_confirmed", "project_record", "test_assumption", "design_judgment"]},
                       reference=SHORT_TEXT)
SITE = object_schema(
    units={"const": "m"}, frame=SHORT_TEXT,
    project_revision={"anyOf": [POSITIVE_REVISION, {"type": "null"}]},
    boundary=object_schema(polygon=POLYGON, origin=ORIGIN),
    buildable_areas=entries(object_schema(polygon=POLYGON, origin=ORIGIN), 1),
    entrance_anchors=entries(object_schema(id=INSTANCE_ID, point=POINT, origin=ORIGIN), 1),
)
INPUT_FIELDS = dict(brief_revision=POSITIVE_REVISION, topology_revision=POSITIVE_REVISION, site=SITE)
INPUT_CONTRACT = Artifact(object_schema(**INPUT_FIELDS))
SPACE = object_schema(id=INSTANCE_ID, room_id={"anyOf": [IDENTIFIER, {"type": "null"}]}, polygon=POLYGON)
OPENING = object_schema(
    id=IDENTIFIER, from_id=INSTANCE_ID, to_id={"anyOf": [INSTANCE_ID, {"type": "null"}]},
    segment=entries(POINT, 2) | {"maxItems": 2, "uniqueItems": True},
)


def row_index(rows, label):
    indexed = {row["id"]: row for row in rows}
    if len(indexed) != len(rows):
        raise ToolError("duplicate_layout_id", f"{label} IDs must be unique")
    return indexed


def require_current(snapshot, key, expected):
    revision, value = snapshot[key]
    if not revision:
        raise ToolError("missing_layout_source", f"Layout requires {key}")
    if revision != expected:
        raise ToolError("stale_dependency", f"Use current {key} revision {revision}")
    return value


def check_coordinates(value):
    # JSON Schema's number type also accepts non-finite Python floats.
    if isinstance(value, dict):
        check_coordinates(list(value.values()))
    elif isinstance(value, list):
        for item in value:
            check_coordinates(item)
    elif isinstance(value, float) and not isfinite(value):
        raise ToolError("invalid_layout_coordinates", "Layout coordinates must be finite")


def check_site(site, snapshot, instances):
    rows = [site["boundary"], *site["buildable_areas"], *site["entrance_anchors"]]
    if site["project_revision"] is not None:
        require_current(snapshot, PROJECT_KEY, site["project_revision"])
    elif any(row["origin"]["kind"] == "project_record" for row in rows):
        raise ToolError("missing_layout_source", "Project-record site conditions require a project revision")

    anchors = row_index(site["entrance_anchors"], "Entrance anchor")
    entrances = {row["id"] for row in instances if row["semantics"]["type"] == "entrance"}
    if anchors.keys() != entrances:
        raise ToolError("layout_entrance_mismatch", "Set one site approach anchor for each topology entrance instance",
                        affected_entities=sorted(anchors.keys() ^ entrances))
    check_coordinates(site)


def check_handoff(value, snapshot):
    brief = require_current(snapshot, BRIEF_KEY, value["brief_revision"])
    topology = require_current(snapshot, TOPOLOGY_KEY, value["topology_revision"])
    if not isinstance(topology, dict) or topology.get("schema_version") != HANDOFF_TOPOLOGY_SCHEMA_VERSION:
        raise ToolError("unsupported_layout_topology", "Layout requires spatial_topology schema version 4")
    if topology.get("brief_revision") != value["brief_revision"]:
        raise ToolError("stale_dependency", "The topology must reference the current formal design brief")

    # Use the upstream artifact contract to verify the explicit instance plan and recomputed readiness.
    validate_value(TOPOLOGY_KEY, SPATIAL_TOPOLOGY, topology, lambda keys: {key: snapshot[key] for key in keys})
    readiness = topology["geometry_readiness"]
    if readiness["status"] != "ready":
        blockers = ", ".join(sorted({row["code"] for row in readiness["blockers"]}))
        affected = sorted({item for row in readiness["blockers"] for item in row["affected_ids"]})
        raise ToolError("layout_topology_blocked", f"Topology is blocked for Layout: {blockers}",
                        affected_entities=affected)
    check_site(value["site"], snapshot, topology["instances"])
    return brief, topology


def prepare_layout_input(store, request):
    """Read one current project snapshot for deterministic, headless tools."""
    validate_value("layout_input", INPUT_CONTRACT, request, store.read)
    described = store.describe(CURRENT_KEYS)
    keys = CURRENT_KEYS if request["site"]["project_revision"] is not None else SOURCE_KEYS
    for key in keys:
        if described[key][2]:
            raise ToolError("stale_dependency", f"Revalidate the current {key} before starting Layout")
    snapshot = {key: (revision, value) for key, (revision, value, _) in described.items()}
    brief, topology = check_handoff(request, snapshot)
    return request | {BRIEF_KEY: brief, TOPOLOGY_KEY: topology}


def check_layout_spaces(value, topology):
    spaces = row_index(value["spaces"], "Space")
    instances = {row["id"]: row["room_id"] for row in topology["instances"]}
    if spaces.keys() != instances.keys():
        raise ToolError("layout_space_mismatch", "Represent every current topology instance exactly once",
                        affected_entities=sorted(spaces.keys() ^ instances.keys()))
    if mismatches := sorted(key for key, row in spaces.items() if row["room_id"] != instances[key]):
        raise ToolError("layout_room_mismatch", "Keep each instance linked to its formal brief room ID",
                        affected_entities=mismatches)


def validate_layout(value, read):
    _, topology = check_handoff(value, read(CURRENT_KEYS))
    check_layout_spaces(value, topology)
    entrances = {row["id"] for row in value["site"]["entrance_anchors"]}
    access = {frozenset((row["from_id"], row["to_id"])) for row in topology["instance_plan"]["relations"]
              if row["kind"] == "access"}
    for row in row_index(value["openings"], "Opening").values():
        start, end = row["from_id"], row["to_id"]
        allowed = start in entrances if end is None else frozenset((start, end)) in access
        if not allowed:
            raise ToolError("layout_opening_mismatch", "An opening must follow formal instance access or a site entrance",
                            affected_entities=(row["id"],))
    check_coordinates(value["spaces"])
    check_coordinates(value["openings"])
    if "delivery" in value:
        # A legacy v1 can still be saved unreviewed. A delivery must match the chosen study.
        from tools.layout_quality import measure
        from tools.layout_design import Snapshot
        from tools.layout_geometry.audit import fingerprint

        binding = value["delivery"]
        study = require_current(read(["layout_study"]), "layout_study", binding["study_revision"])
        index = binding["candidate"] - 1
        if index >= len(study["alternatives"]):
            raise ToolError("unknown_candidate", "Select a measured candidate from the current study")
        row = study["alternatives"][index]
        if (row["layout"] != {k: v for k, v in value.items() if k != "delivery"}
                or binding["assessment_sha256"] != fingerprint(row["assessment"])
                or binding["criteria"] != row["options"]["criteria"]):
            raise ToolError("unbound_layout", "Delivery does not match the selected study and measurements")
        measure(Snapshot(read), value)


def layout_dependencies(value):
    sources = [(BRIEF_KEY, value["brief_revision"]), (TOPOLOGY_KEY, value["topology_revision"])]
    if (revision := value["site"]["project_revision"]) is not None:
        sources.append((PROJECT_KEY, revision))
    return sources


FLOOR_LAYOUT = Artifact(
    object_schema(schema_version={"const": 1}, geometry_review={"const": "unverified"},
                  **INPUT_FIELDS, spaces=entries(SPACE, 1), openings=entries(OPENING)),
    validate_layout,
    layout_dependencies,
)


# Optional for archived v1 geometry. Only the controlled publication tool creates a delivery.
FLOOR_LAYOUT.schema["properties"]["delivery"] = object_schema(
    study_revision=POSITIVE_REVISION, candidate=POSITIVE_REVISION, decision=SHORT_TEXT,
    geometry_sha256=SHORT_TEXT, assessment_sha256=SHORT_TEXT, method=SHORT_TEXT,
    criteria=entries({"type": "object"}), checks={"type": "object"},
)
