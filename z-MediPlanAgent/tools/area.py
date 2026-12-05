"""Deterministic schedule checks carried over from V1's area accounting."""

from math import fsum

from jsonschema import Draft202012Validator

from core.artifacts import PAGE_BYTES, byte_size
from core.runtime import Artifact, SHORT_TEXT, Tool, ToolError, object_schema


SCHEDULES = ("area_schedule", "area_alternative")
ROW = object_schema(id={"type": "string", "minLength": 1, "maxLength": 80, "pattern": r"\S"},
                    count={"type": ["integer", "null"], "minimum": 1, "maximum": 100_000},
                    target_net_m2={"type": ["number", "null"], "exclusiveMinimum": 0, "maximum": 1_000_000})
SCHEDULE = Draft202012Validator({"type": "array", "minItems": 1, "maxItems": 1000, "items": ROW})


def check_schedule(read, key, expected_revision):
    revision, rows = read([key])[key]
    if not revision:
        raise ToolError("missing_schedule", f"Project state has no {key}")
    if revision != expected_revision:
        raise ToolError("stale_revision", f"Read {key} again; its current revision is {revision}")
    issue = next(SCHEDULE.iter_errors(rows), None)
    if issue:
        location = ".".join(map(str, issue.absolute_path)) or "schedule"
        raise ToolError("invalid_schedule", f"Invalid schedule data at {location} ({issue.validator})",
                        affected_entities=(location,))
    ids, missing, areas = set(), [], []
    for row in rows:
        identifier = row["id"].strip()
        if identifier in ids:
            raise ToolError("duplicate_space", f"Space ID {identifier} occurs more than once in {key}",
                            affected_entities=(identifier,))
        ids.add(identifier)
        count, area = row["count"], row["target_net_m2"]
        if count is None or area is None:
            missing.append(identifier)
        else:
            areas.append(count * area)
    subtotal = round(fsum(areas), 5)
    return {"source": key, "source_revision": revision, "space_types": len(rows), "missing_ids": missing,
            "net_m2": None if missing else subtotal, "known_net_m2": subtotal,
            "status": "incomplete" if missing else "verified"}


def validate_area_memo(value, read):
    try:
        result = check_schedule(read, value["source"], value["source_revision"])
    except ToolError as error:
        raise ToolError("invalid_artifact", f"area_memo source check failed ({error.code}): {error}") from error
    if result["status"] != "verified":
        raise ToolError("invalid_artifact", "area_memo requires a complete source schedule; "
                        f"{len(result['missing_ids'])} space types have missing inputs")
    if value["net_m2"] != result["net_m2"]:
        raise ToolError("invalid_artifact", f"area_memo.net_m2 must equal the verified total {result['net_m2']} m²")


AREA_MEMO_SCHEMA = object_schema(
    source={"enum": list(SCHEDULES), "description": "Project key of the schedule used for the calculation."},
    source_revision={"type": "integer", "minimum": 1, "description": "Current revision of the verified source schedule."},
    net_m2={"type": "number", "minimum": 0, "description": "Verified total net area in square metres for that schedule."},
)
AREA_MEMO_SCHEMA["properties"]["evidence"] = SHORT_TEXT | {"description": "Optional note about the supporting review."}
AREA_MEMO = Artifact(AREA_MEMO_SCHEMA, validate_area_memo, lambda value: [(value["source"], value["source_revision"])])


def area_tool(store):
    def check(args):
        result = check_schedule(store.read, args["schedule"], args["expected_revision"])
        if byte_size(result) > PAGE_BYTES:
            missing = result.pop("missing_ids")
            result.update(missing_count=len(missing), missing_ids_sample=missing[:5])
        return result

    return Tool("check_area", "Review a saved schedule and calculate sum(count × target_net_m2) without modifying state. "
                "Returns verified totals, missing IDs (a count and sample for long lists), or a validation error.",
                object_schema(schedule={"enum": list(SCHEDULES)},
                              expected_revision={"type": "integer", "minimum": 1,
                                                 "description": "Current revision of the selected schedule."}), check)
