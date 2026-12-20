"""Assemble a private, versioned brief in batches and promote it atomically."""

from core.artifacts import Artifact, validate_value
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
from tools.brief_areas import summarize_areas
from tools.design_brief import (
    AREA, BRIEF_KEY, BRIEF_SCHEMA, COUNT, DESIGN_BRIEF, IDENTIFIER, RELATIONSHIP, REVISION_FEEDBACK, ROOM_INPUT,
    check_confirmed_inputs, entries, merge_knowledge_row, merge_rows,
)
from tools.design_issues import ISSUE_CHANGES, ISSUES_KEY, issue_responses


DRAFT_KEY = "design_brief_draft"
COVERAGE = object_schema(room_types=COUNT | {"type": ["integer", "null"]},
                         room_names=entries(SHORT_TEXT) | {"uniqueItems": True},
                         room_specific_requirements={"type": "boolean", "description": (
                             "Set true only when the assignment explicitly requires a dedicated requirement for every "
                             "room type. Each of those requirements must reference exactly one room ID. Omit or set "
                             "false for group-level and shared requirements, or to correct an unintended draft gate."
                         )},
                         confirmed_site_m2=AREA | {"type": ["number", "null"]},
                         confirmed_rooms=entries(ROOM_INPUT)) | {"required": []}
COLLECTIONS = {"groups": "remove_group_ids", "rooms": "remove_room_ids",
               "requirements": "remove_requirement_ids"}
RELATION_KEYS = ("from_id", "to_id", "relation")
LINK_ID = object_schema(**{key: RELATIONSHIP["properties"][key] for key in RELATION_KEYS})


def partial_row(schema, *identity):
    return schema | {"required": list(identity), "minProperties": len(identity) + 1}


PARTIAL_FIELDS = {key: value for key, value in BRIEF_SCHEMA["properties"].items() if key != REVISION_FEEDBACK} | {
    key: entries(partial_row(BRIEF_SCHEMA["properties"][key]["items"], "id"))
    for key in COLLECTIONS
} | {"site": partial_row(BRIEF_SCHEMA["properties"]["site"]),
     "relationships": entries(partial_row(RELATIONSHIP, *RELATION_KEYS))}
PARTIAL_BRIEF = object_schema(**PARTIAL_FIELDS) | {"required": []}
DRAFT = Artifact(object_schema(base_revision=REVISION, coverage=COVERAGE, brief=PARTIAL_BRIEF))
REMOVALS = {key: entries(IDENTIFIER, 1) | {"uniqueItems": True} for key in COLLECTIONS.values()}
PATCH = object_schema(**PARTIAL_FIELDS, **REMOVALS,
                      remove_relationships=entries(LINK_ID, 1)) | {"required": [], "minProperties": 1}


def merge_relationships(rows, additions, removals):
    def identity(row):
        return tuple(row[key] for key in RELATION_KEYS)

    result = {identity(row): row for row in rows}
    removed = {identity(row) for row in removals}
    updates = {identity(row): row for row in additions}
    if removed - result.keys() or removed & updates.keys():
        raise ToolError("invalid_input", "Relationship removals must exist and cannot also be updated")
    if len(updates) != len(additions):
        raise ToolError("invalid_input", "Relationship updates must have distinct identities")
    for key, row in updates.items():
        result[key] = merge_knowledge_row(result.get(key, {}), row)
    return [row for key, row in result.items() if key not in removed]


def apply_patch(previous, patch):
    merged_keys = {*COLLECTIONS, "relationships", "site"}
    updated = previous | {key: value for key, value in patch.items() if key in PARTIAL_FIELDS and key not in merged_keys}
    if "site" in patch:
        site = previous.get("site", {})
        updated["site"] = site | {key: merge_knowledge_row(site.get(key, {}), value)
                                  for key, value in patch["site"].items()}
    for key, removal_key in COLLECTIONS.items():
        if key in patch or removal_key in patch:
            updated[key] = merge_rows(previous.get(key, []), patch.get(key, []), patch.get(removal_key, []))
    if "relationships" in patch or "remove_relationships" in patch:
        updated["relationships"] = merge_relationships(previous.get("relationships", []),
                                                       patch.get("relationships", []),
                                                       patch.get("remove_relationships", []))
    return updated


def create_brief(args, read):
    base_revision, current = read([BRIEF_KEY])[BRIEF_KEY]
    if args["base_revision"] != base_revision:
        raise ToolError("stale_brief", f"The current formal brief is revision {base_revision}")
    if base_revision:
        if "ground_program" in current:
            raise ToolError("linked_brief", "This formal brief is already published. For linked changes use "
                            "program_ground_floor and preserve the project conditions.", retry_unchanged=False)
        validate_value(BRIEF_KEY, DESIGN_BRIEF, current, read)
    previous = current if base_revision else {
        "groups": [], "rooms": [], "requirements": [], "relationships": [], "open_questions": [],
        "project_revision": None,
    }
    previous = {key: value for key, value in previous.items() if key != REVISION_FEEDBACK}
    return {"base_revision": base_revision, "coverage": args.get("coverage", {}),
            "brief": apply_patch(previous, args.get("patch", {}))}


def update_brief(args, read):
    state = read([DRAFT_KEY, BRIEF_KEY])
    draft_revision, draft = state[DRAFT_KEY]
    if not draft_revision:
        raise ToolError("missing_draft", "Create a working draft first")
    validate_value(DRAFT_KEY, DRAFT, draft, read)
    base_revision = state[BRIEF_KEY][0]
    if draft["base_revision"] != base_revision:
        raise ToolError("stale_brief", f"The formal brief is now revision {base_revision}; start from that version")
    previous = draft["brief"]
    updated = apply_patch(previous, args.get("patch", {}))
    coverage = draft["coverage"] | args.get("coverage", {})
    if updated == previous and coverage == draft["coverage"]:
        raise ToolError("no_changes", "The batch does not change this draft")
    return draft | {"brief": updated, "coverage": coverage}


def check_coverage(coverage, brief):
    rooms = brief["rooms"]
    names = {row["name"] for row in rooms}
    missing_names = sorted(set(coverage.get("room_names", ())) - names)
    if missing_names:
        raise ToolError("draft_incomplete", f"Draft is missing {len(missing_names)} planned room types",
                        affected_entities=missing_names[:20])
    expected = coverage.get("room_types")
    if expected is not None and len(rooms) != expected:
        raise ToolError("draft_incomplete", f"Expected {expected} room types, found {len(rooms)}")
    if coverage.get("room_specific_requirements"):
        covered = {row["entity_ids"][0] for row in brief["requirements"] if len(row["entity_ids"]) == 1}
        missing_ids = sorted({row["id"] for row in rooms} - covered)
        if missing_ids:
            raise ToolError("draft_incomplete", f"Missing dedicated requirements for {len(missing_ids)} room types",
                            affected_entities=missing_ids[:20])


def promote_brief(args, read):
    state = read([DRAFT_KEY, BRIEF_KEY])
    draft_revision, draft = state[DRAFT_KEY]
    if not draft_revision or draft_revision != args["draft_revision"]:
        raise ToolError("stale_draft", f"Read the working draft again. Its current revision is {draft_revision}")
    validate_value(DRAFT_KEY, DRAFT, draft, read)
    base_revision, base = state[BRIEF_KEY]
    if draft["base_revision"] != base_revision:
        raise ToolError("stale_brief", f"The draft predates formal brief revision {base_revision}")
    brief = draft["brief"]
    validate_value(BRIEF_KEY, DESIGN_BRIEF, brief, read)
    summarize_areas(brief["rooms"])
    check_coverage(draft["coverage"], brief)
    if reason := check_confirmed_inputs(draft["coverage"], brief):
        raise ToolError("draft_incomplete", reason)
    if base and brief == {key: value for key, value in base.items() if key != REVISION_FEEDBACK}:
        raise ToolError("no_changes", "The draft does not change the current formal brief")
    if changes := args.get("issue_responses"):
        brief = brief | {REVISION_FEEDBACK: issue_responses(changes, read, target=BRIEF_KEY,
                                                          base_revision=base_revision)}
    return brief


CREATE_BRIEF_DRAFT = Tool(
    "create_brief_draft",
    "Create the working design brief draft from the current formal base (0 for a new brief). Supply the current "
    "working draft revision or 0 if absent. Record known delivery coverage and confirmed values. An optional small "
    "initial patch can seed the draft. Creating again replaces the working draft and retains its history.",
    object_schema(expected_revision=REVISION, base_revision=REVISION, coverage=COVERAGE, patch=PATCH)
    | {"required": ["expected_revision", "base_revision"]},
    create_brief, publishes=DRAFT_KEY,
)
UPDATE_BRIEF_DRAFT = Tool(
    "update_brief_draft",
    "Apply only changed fields to the current working draft. Groups, rooms and requirements merge by ID, "
    "relationships by endpoints and relation, and site by field. Use explicit removal IDs to delete entries. "
    "When changing a measurement, give the value, status and basis together. Update coverage when the agreed "
    "delivery scope changes. A basis wording edit preserves existing evidence. Explicitly pass [] to withdraw all "
    "evidence on a row. For substantive changes, include the evidence still applicable to the new claim.",
    object_schema(expected_revision=REVISION, patch=PATCH, coverage=COVERAGE | {"minProperties": 1})
    | {"required": ["expected_revision"], "anyOf": [{"required": ["patch"]}, {"required": ["coverage"]}]},
    update_brief, publishes=DRAFT_KEY,
)
PUBLISH_BRIEF = Tool(
    "publish_design_brief",
    "Validate and atomically publish the exact current working draft as the formal design brief. "
    "Use the current formal expected_revision and the separate working draft revision. For ordinary drafting "
    "or user revisions, omit issue_responses or pass []. To answer a reported design issue, include its exact ID "
    "from design_issues and the applied change.",
    object_schema(expected_revision=REVISION, draft_revision=REVISION | {"minimum": 1},
                  issue_responses=ISSUE_CHANGES) | {"required": ["expected_revision", "draft_revision"]},
    promote_brief, publishes=BRIEF_KEY, failure_dependencies=("project", BRIEF_KEY, DRAFT_KEY, ISSUES_KEY),
)
