"""Validate and publish outpatient programming artifacts through the Core store."""

from core.artifacts import Artifact, validate_value
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema


BRIEF_KEY = "design_brief"
IDENTIFIER = {"type": "string", "pattern": r"^[A-Za-z][A-Za-z0-9_-]{0,39}$"}
STATUS = {"enum": ["user_confirmed", "project_record", "inferred", "assumption", "pending"]}
AREA = {"type": "number", "exclusiveMinimum": 0}
COUNT = {"type": "integer", "minimum": 1}


def entries(item, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum}


def judgment(value):
    return object_schema(value={"anyOf": [value, {"type": "null"}]}, status=STATUS, basis=SHORT_TEXT)


GROUP = object_schema(id=IDENTIFIER, name=SHORT_TEXT)
ROOM = object_schema(id=IDENTIFIER, group_id=IDENTIFIER, name=SHORT_TEXT,
                     count=judgment(COUNT), unit_net_m2=judgment(AREA))
REQUIREMENT = object_schema(
    id=IDENTIFIER, kind={"enum": ["service", "site", "access", "circulation", "relationship", "other"]},
    entity_ids=entries(IDENTIFIER),
    priority={"enum": ["required", "preferred", "provisional"]},
    description=SHORT_TEXT, status=STATUS, basis=SHORT_TEXT,
)
RELATIONSHIP = object_schema(
    from_id=IDENTIFIER, to_id=IDENTIFIER,
    relation={"enum": ["adjacent", "near", "separate", "direct_access"]},
    status=STATUS, basis=SHORT_TEXT,
)
BRIEF_SCHEMA = object_schema(
    summary=SHORT_TEXT,
    site=object_schema(site_m2=judgment(AREA), buildable_footprint_m2=judgment(AREA),
                       target_gross_floor_m2=judgment(AREA)),
    groups=entries(GROUP, 1), rooms=entries(ROOM, 1), requirements=entries(REQUIREMENT),
    relationships=entries(RELATIONSHIP), open_questions=entries(SHORT_TEXT),
    project_revision={"type": ["integer", "null"], "minimum": 1,
                      "description": "Current project revision if relied upon, otherwise null."},
)


def by_id(rows):
    index = {row["id"]: row for row in rows}
    if len(index) != len(rows):
        raise ToolError("invalid_artifact", "Identifiers must be unique within each collection")
    return index


def validate_brief(value, _read):
    groups = by_id(value["groups"])
    rooms = by_id(value["rooms"])
    by_id(value["requirements"])
    if groups.keys() & rooms.keys():
        raise ToolError("invalid_artifact", "Room and group identifiers must be distinct")
    entities = groups.keys() | rooms.keys()
    measurements = list(value["site"].values())
    for room in rooms.values():
        if room["group_id"] not in groups:
            raise ToolError("invalid_artifact", f"Unknown group for room {room['id']}")
        measurements.extend((room["count"], room["unit_net_m2"]))
    for item in measurements:
        if (item["value"] is None) != (item["status"] == "pending"):
            raise ToolError("invalid_artifact", "An unknown quantity must be null and marked pending")
    for requirement in value["requirements"]:
        if set(requirement["entity_ids"]) - entities:
            raise ToolError("invalid_artifact", f"Unknown entity in requirement {requirement['id']}")
        if requirement["priority"] == "required" and requirement["status"] not in {"user_confirmed", "project_record"}:
            raise ToolError("invalid_artifact", f"Required condition {requirement['id']} needs a confirmed source")
    for relationship in value["relationships"]:
        start, end = relationship["from_id"], relationship["to_id"]
        if start == end or {start, end} - entities:
            raise ToolError("invalid_artifact", "A relationship must reference two distinct room or group IDs")
    if value["project_revision"] is None and any(
        row["status"] == "project_record"
        for row in (*measurements, *value["requirements"], *value["relationships"])
    ):
        raise ToolError("invalid_artifact", "A project-record condition must reference a project revision")


def dependencies(value):
    revision = value["project_revision"]
    return [("project", revision)] if revision is not None else []


DESIGN_BRIEF = Artifact(BRIEF_SCHEMA, validate_brief, dependencies)
EDIT_ROOM = object_schema(**ROOM["properties"]) | {"required": ["id"], "minProperties": 2}
CHANGES = object_schema(**{key: schema for key, schema in BRIEF_SCHEMA["properties"].items() if key != "rooms"},
                        edit_rooms=entries(EDIT_ROOM, 1),
                        remove_room_ids=entries(IDENTIFIER, 1) | {"uniqueItems": True})
CHANGES = CHANGES | {"required": [], "minProperties": 1}


def publish_brief(args, read):
    if "draft" in args:
        return args["draft"]
    _, previous = read([BRIEF_KEY])[BRIEF_KEY]
    validate_value(BRIEF_KEY, DESIGN_BRIEF, previous, read)
    changes = args["changes"]
    edits = by_id(changes.get("edit_rooms", []))
    removed = set(changes.get("remove_room_ids", []))
    rooms = by_id(previous["rooms"])
    if removed - rooms.keys() or removed & edits.keys():
        raise ToolError("invalid_input", "Removal IDs must exist and cannot also be edited")
    for room_id in removed:
        del rooms[room_id]
    for room_id, edit in edits.items():
        rooms[room_id] = rooms.get(room_id, {}) | edit
    updated = previous | {key: value for key, value in changes.items() if key in previous}
    updated["rooms"] = list(rooms.values())
    if updated == previous:
        raise ToolError("no_changes", "The revision does not change the current design brief")
    return updated


PUBLISH_BRIEF = Tool(
    "publish_design_brief",
    "Publish an initial outpatient design brief or revise an existing one. For edits, send only changed "
    "sections and room fields. Use existing room IDs to edit rooms, newly assigned IDs to add rooms, "
    "and explicit IDs to remove rooms. Any included non-room collection replaces that entire collection.",
    {"type": "object", "properties": {"expected_revision": REVISION}, "required": ["expected_revision"], "oneOf": [
        object_schema(expected_revision=REVISION | {"const": 0}, draft=BRIEF_SCHEMA),
        object_schema(expected_revision=REVISION | {"minimum": 1}, changes=CHANGES),
    ]},
    publish_brief, publishes=BRIEF_KEY,
)
