"""Deterministic schedule checks carried over from V1's area accounting."""

from math import fsum

from jsonschema import Draft202012Validator

from core.runtime import Tool, ToolError, object_schema


SCHEDULES = ("area_schedule", "area_alternative")
ROW = object_schema(id={"type": "string", "minLength": 1, "maxLength": 80, "pattern": r"\S"},
                    count={"type": ["integer", "null"], "minimum": 1, "maximum": 100_000},
                    target_net_m2={"type": ["number", "null"], "exclusiveMinimum": 0, "maximum": 1_000_000})
SCHEDULE = Draft202012Validator({"type": "array", "minItems": 1, "maxItems": 1000, "items": ROW})


def area_tool(store):
    def check(args):
        key = args["schedule"]
        revision, rows = store.read([key])[key]
        if not revision:
            raise ToolError("missing_schedule", f"Project state has no {key}")
        if revision != args["expected_revision"]:
            raise ToolError("stale_revision", f"Read {key} again; its current revision is {revision}")
        issue = next(SCHEDULE.iter_errors(rows), None)
        if issue:
            location = ".".join(map(str, issue.absolute_path)) or "schedule"
            raise ToolError("invalid_schedule", f"Invalid schedule data at {location} ({issue.validator})")
        ids, missing, areas = set(), [], []
        for row in rows:
            identifier = row["id"].strip()
            if identifier in ids:
                raise ToolError("duplicate_space", f"Space ID {identifier} occurs more than once in {key}")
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

    return Tool("check_area", "Check a saved schedule and calculate sum(count × target_net_m2). "
                "Returns a verified total, missing space IDs, or a validation error for the selected revision.",
                object_schema(schedule={"enum": list(SCHEDULES)},
                              expected_revision={"type": "integer", "minimum": 1}), check)
