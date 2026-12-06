"""Project the relevant section of the Analyst's working brief."""

from math import fsum, isfinite

from core.artifacts import read_collection
from core.store import StaleState
from core.tools import REVISION, Tool, ToolError, object_schema
from tools.design_brief import BRIEF_SCHEMA, IDENTIFIER, by_id
from tools.design_brief_draft import DRAFT_KEY


READ_BRIEF_DRAFT = "read_brief_draft"
VIEWS = ("summary", "groups", "group", "rooms", "areas", "site", "requirements", "relationships", "coverage")
READ_SCHEMA = object_schema(view={"enum": list(VIEWS)}, revision=REVISION | {"minimum": 1},
                            group_id=IDENTIFIER, requirement_id=IDENTIFIER, offset=REVISION,
                            limit={"type": "integer", "minimum": 1, "maximum": 50}) | {"required": ["view"]}


def summarize_areas(rooms):
    subtotals = []
    try:
        for room in rooms:
            count = room.get("count", {}).get("value")
            area = room.get("unit_net_m2", {}).get("value")
            if count is not None and area is not None:
                subtotals.append(count * area)
        known = round(fsum(subtotals), 5)
        if not isfinite(known):
            raise OverflowError
    except OverflowError:
        raise ToolError("invalid_area", "The known net area exceeds the calculation range") from None
    missing = len(rooms) - len(subtotals)
    return {"room_types": len(rooms), "missing_room_types": missing, "known_net_m2": known,
            "net_m2": known if not missing else None}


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
    if "group_id" in args and view not in ("group", "rooms", "areas"):
        raise ToolError("invalid_input", "group_id applies to group, rooms and areas views")
    if "requirement_id" in args and view != "requirements":
        raise ToolError("invalid_input", "requirement_id applies to the requirements view")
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
            return result | summarize_areas(rooms)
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
                "coverage. Rooms and net areas can be filtered by group_id. Use requirement_id for one constraint. "
                "Continue a page using its revision and next_offset.",
                READ_SCHEMA, lambda args: read_draft(args, store.read))
