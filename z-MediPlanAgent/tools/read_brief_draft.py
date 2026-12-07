"""Project the relevant section of the Analyst's working brief."""

from core.artifacts import read_collection
from core.store import StaleState
from core.tools import REVISION, Tool, ToolError, object_schema
from tools.brief_areas import group_area_stats, summarize_areas
from tools.design_brief import BRIEF_SCHEMA, IDENTIFIER, by_id
from tools.design_brief_draft import DRAFT_KEY


READ_BRIEF_DRAFT = "read_brief_draft"
VIEWS = ("summary", "groups", "group", "rooms", "areas", "site", "requirements", "relationships", "coverage")
READ_SCHEMA = object_schema(view={"enum": list(VIEWS)}, revision=REVISION | {"minimum": 1},
                            group_id=IDENTIFIER, requirement_id=IDENTIFIER, offset=REVISION,
                            limit={"type": "integer", "minimum": 1, "maximum": 50}) | {"required": ["view"]}


def read_draft(args, read):
    revision, draft = read([DRAFT_KEY])[DRAFT_KEY]
    if not revision:
        raise ToolError("missing_draft", "Create a working draft first")
    if args.get("revision", revision) != revision:
        raise StaleState(DRAFT_KEY, revision)
    offset, limit = args.get("offset", 0), args.get("limit", 15)
    if offset and "revision" not in args:
        raise ToolError("invalid_input", "Use the revision from the previous page when continuing")
    brief, view = draft["brief"], args["view"]
    result = {"artifact": {"key": DRAFT_KEY, "revision": revision}, "base_revision": draft["base_revision"],
              "view": view}
    if view == "summary":
        return result | {"summary": brief.get("summary"), "missing_sections": [
            key for key in BRIEF_SCHEMA["required"] if key not in brief or (key in ("groups", "rooms") and not brief[key])
        ], "counts": {key: len(brief.get(key, []))
                      for key in ("groups", "rooms", "requirements", "relationships", "open_questions")}}
    if view in ("group", "rooms", "areas"):
        rooms = brief.get("rooms", [])
        if view == "group" and "group_id" not in args:
            raise ToolError("invalid_input", "Provide group_id to read a functional group")
        if group_id := args.get("group_id"):
            group = by_id(brief.get("groups", [])).get(group_id)
            if group is None:
                raise ToolError("missing_group", f"No functional group {group_id} in the draft")
            result["group"] = group
            rooms = [room for room in rooms if room.get("group_id") == group_id]
        if view == "areas":
            result.update(summarize_areas(rooms))
            if not group_id:
                return read_collection(group_area_stats(brief.get("groups", []), rooms), result, offset, limit)
            return result
        return read_collection(rooms, result, offset, limit)
    if view == "requirements" and (requirement_id := args.get("requirement_id")):
        requirement = by_id(brief.get("requirements", [])).get(requirement_id)
        if requirement is None:
            raise ToolError("missing_requirement", f"No requirement {requirement_id} in the draft")
        return result | {"requirement": requirement}
    value = draft["coverage"] if view == "coverage" else brief.get(view, {} if view == "site" else [])
    return read_collection(value, result, offset, limit)


def read_brief_draft_tool(store):
    return Tool(READ_BRIEF_DRAFT, "Read the Analyst's current working draft without returning the full brief. "
                "Select summary, groups, one group with its rooms, rooms, areas, site, requirements, relationships or "
                "coverage. Omit group_id for total net area plus group subtotals in one areas read, or provide an exact "
                "group ID to filter rooms or areas. Use requirement_id for one constraint. "
                "Continue a page using its revision and next_offset.",
                READ_SCHEMA, lambda args: read_draft(args, store.read))
