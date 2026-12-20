"""Validate and publish outpatient programming artifacts through the Core store."""

from core.artifacts import Artifact
from core.tools import SHORT_TEXT, ToolError, object_schema
from tools.design_issues import ISSUE_RESPONSE
from tools.knowledge_evidence import ADOPTED_EVIDENCE


BRIEF_KEY = "design_brief"
REVISION_FEEDBACK = "revision_feedback"
IDENTIFIER = {"type": "string", "pattern": r"^[A-Za-z][A-Za-z0-9_-]{0,39}$"}
STATUS = {
    "enum": ["user_confirmed", "project_record", "inferred", "assumption", "pending"],
    "description": (
        "Use project_record only for conditions from a stored project revision. "
        "For conclusions from standards or cases, use inferred and cite them in basis."
    ),
}
AREA = {"type": "number", "exclusiveMinimum": 0}
COUNT = {"type": "integer", "minimum": 1}
ROOM_INPUT = {
    "type": "object", "additionalProperties": False,
    "properties": {"room_id": IDENTIFIER, "name": {"type": "string", "minLength": 1, "maxLength": 120},
                   "count": COUNT, "unit_net_m2": AREA},
    "allOf": [
        {"anyOf": [{"required": ["room_id"]}, {"required": ["name"]}]},
        {"anyOf": [{"required": ["count"]}, {"required": ["unit_net_m2"]}]},
    ],
}


def entries(item, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum}


def knowledge_backed(schema):
    return schema | {"properties": schema["properties"] | {"knowledge_evidence": ADOPTED_EVIDENCE}}


def judgment(value):
    return knowledge_backed(object_schema(value={"anyOf": [value, {"type": "null"}]}, status=STATUS, basis=SHORT_TEXT))


GROUP = object_schema(id=IDENTIFIER, name=SHORT_TEXT)
ROOM = object_schema(id=IDENTIFIER, group_id=IDENTIFIER, name=SHORT_TEXT,
                     count=judgment(COUNT), unit_net_m2=judgment(AREA))
REQUIREMENT = knowledge_backed(object_schema(
    id=IDENTIFIER, kind={"enum": ["service", "site", "access", "circulation", "relationship", "other"]},
    entity_ids=entries(IDENTIFIER) | {"description": "For a new project-wide requirement, pass an empty list."},
    priority={"enum": ["required", "preferred", "provisional"]},
    description=SHORT_TEXT, status=STATUS, basis=SHORT_TEXT,
))
RELATIONSHIP = knowledge_backed(object_schema(
    from_id=IDENTIFIER, to_id=IDENTIFIER,
    relation={"enum": ["adjacent", "near", "separate", "direct_access"]},
    status=STATUS, basis=SHORT_TEXT,
))
BRIEF_SCHEMA = object_schema(
    summary=SHORT_TEXT,
    site=object_schema(site_m2=judgment(AREA), buildable_footprint_m2=judgment(AREA),
                       target_gross_floor_m2=judgment(AREA)),
    groups=entries(GROUP, 1), rooms=entries(ROOM, 1), requirements=entries(REQUIREMENT),
    relationships=entries(RELATIONSHIP), open_questions=entries(SHORT_TEXT),
    project_revision={"type": ["integer", "null"], "minimum": 1,
                      "description": "Current project revision if relied upon, otherwise null."},
)
BRIEF_SCHEMA["properties"][REVISION_FEEDBACK] = entries(ISSUE_RESPONSE, 1) | {"maxItems": 10}


def by_id(rows):
    index = {row["id"]: row for row in rows}
    if len(index) != len(rows):
        raise ToolError("invalid_artifact", "Identifiers must be unique within each collection")
    return index


def brief_evidence_rows(brief):
    yield from brief.get("requirements", ())
    yield from brief.get("relationships", ())
    yield from brief.get("site", {}).values()
    for room in brief.get("rooms", ()):
        yield room.get("count", {})
        yield room.get("unit_net_m2", {})


def merge_knowledge_row(previous, edit):
    merged = previous | edit
    if ("knowledge_evidence" in previous and "knowledge_evidence" not in edit
            and any(key != "basis" and previous.get(key) != value for key, value in edit.items())):
        merged.pop("knowledge_evidence")
    return merged


def validate_brief(value, _read):
    if "ground_program" in value:
        from tools.ground_program import validate_ground_brief

        validate_ground_brief(value, _read)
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


# A computed floor programme is published only by its tool, never a free-form draft patch.
GROUND = object_schema(case={"type": "object"}, proposal={"type": "object"},
                       project_fields=entries(SHORT_TEXT))
DESIGN_BRIEF = Artifact(BRIEF_SCHEMA | {"properties": BRIEF_SCHEMA["properties"] | {"ground_program": GROUND}},
                        validate_brief, dependencies)


def check_confirmed_inputs(scope, brief):
    area = brief["site"]["site_m2"]
    confirmed_site = scope.get("confirmed_site_m2")
    if confirmed_site is not None and (area["value"], area["status"]) != (confirmed_site, "user_confirmed"):
        return "The design brief must preserve the confirmed site area"
    for expected in scope.get("confirmed_rooms", ()):
        identity_key = "id" if "room_id" in expected else "name"
        identity = expected.get("room_id", expected.get("name"))
        matching = [room for room in brief["rooms"] if room[identity_key] == identity]
        if len(matching) != 1:
            return f"Expected exactly one room entry for confirmed requirements: {identity}"
        for field in ("count", "unit_net_m2"):
            value = matching[0][field]
            if field in expected and (value["value"], value["status"]) != (expected[field], "user_confirmed"):
                return f"Room {identity} must preserve its confirmed {field}"
    return None


def merge_rows(rows, updates, removals=()):
    current, edits = by_id(rows), by_id(updates)
    removed = set(removals)
    if removed - current.keys() or removed & edits.keys():
        raise ToolError("invalid_input", "Removal IDs must exist and cannot also be edited")
    for row_id in removed:
        del current[row_id]
    for row_id, edit in edits.items():
        base = current.get(row_id, {})
        revised = merge_knowledge_row(base, edit)
        for field in ("count", "unit_net_m2"):
            if field in edit:
                revised[field] = merge_knowledge_row(base.get(field, {}), edit[field])
        current[row_id] = revised
    return list(current.values())
