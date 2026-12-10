"""Calculate room net areas for working drafts and exact formal brief revisions."""

from collections import defaultdict
from math import fsum, isfinite

from core.artifacts import read_collection
from core.store import StaleState
from core.tools import REVISION, Tool, ToolError, object_schema
from tools.design_brief import BRIEF_KEY, brief_evidence_rows


READ_BRIEF_AREAS = "read_design_brief_areas"


def summarize_areas(rooms):
    subtotals = []
    try:
        for room in rooms:
            count, area = room.get("count", {}), room.get("unit_net_m2", {})
            if all(item.get("value") is not None and item["status"] != "pending" for item in (count, area)):
                subtotals.append(count["value"] * area["value"])
        known = round(fsum(subtotals), 5)
        if not isfinite(known):
            raise OverflowError
    except OverflowError:
        raise ToolError("invalid_area", "The known net area exceeds the calculation range") from None
    missing = len(rooms) - len(subtotals)
    return {"room_types": len(rooms), "missing_room_types": missing, "known_net_m2": known,
            "net_m2": known if not missing else None}


def group_area_stats(groups, rooms):
    rooms_by_group = defaultdict(list)
    for room in rooms:
        rooms_by_group[room["group_id"]].append(room)
    return [{"group_id": group["id"], "name": group["name"],
             **summarize_areas(rooms_by_group[group["id"]])} for group in groups]


def read_brief_areas(args, store):
    revision, brief, stale = store.describe([BRIEF_KEY])[BRIEF_KEY]
    if not revision:
        raise ToolError("missing_brief", "No formal design brief has been published")
    if args["revision"] != revision:
        raise StaleState(BRIEF_KEY, revision)
    if stale:
        raise ToolError("stale_artifact", "The formal brief's source has changed")
    rooms = brief["rooms"]
    evidence_count = sum(len(row.get("knowledge_evidence", ())) for row in brief_evidence_rows(brief))
    result = {"artifact": {"key": BRIEF_KEY, "revision": revision}, "site": brief["site"],
              "evidence_reference_count": evidence_count}
    return read_collection(group_area_stats(brief["groups"], rooms),
                           result | {"area_statistics": summarize_areas(rooms)}, args.get("offset", 0), 20)


def read_brief_areas_tool(store):
    return Tool(READ_BRIEF_AREAS, "Read the authoritative computed net area and paginated group subtotals for "
                "the current formal brief revision. Pass only revision to get the overall totals and first page "
                "of group subtotals together. Continue only if next_offset is set. An incomplete net area is null; known_net_m2 refers only "
                "to rooms with both measurements. Site and gross target are separate. Reuse these figures "
                "for every delivered net total, regardless of prose in the artifact. The evidence_reference_count "
                "counts structured citations on this revision. Read the relevant artifact items for the actual "
                "citations and applicability before reporting which requirements they support.",
                object_schema(revision=REVISION | {"minimum": 1},
                              offset=REVISION | {"description": "Use next_offset to continue, or 0 for the first page."})
                | {"required": ["revision"]}, lambda args: read_brief_areas(args, store))
