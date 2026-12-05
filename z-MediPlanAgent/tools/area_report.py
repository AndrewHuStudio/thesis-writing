"""Publish full area review results for handoff and later inspection."""

from core.artifacts import Artifact
from core.tools import REVISION, Tool, ToolError, object_schema
from tools.area import SCHEDULES, check_schedule


AREA_REPORT_KEY = "area_review_report"
AREA_FINDINGS = ("invalid_schedule", "duplicate_space")
SOURCE = {"enum": list(SCHEDULES)}
SOURCE_REVISION = {"type": "integer", "minimum": 1}
AREA_ERROR = object_schema(code={"enum": list(AREA_FINDINGS)}, message={"type": "string"})
AREA_ERROR["properties"]["affected_entities"] = {"type": "array", "items": {"type": "string"}}
AREA_REVIEW_ROW = {
    "oneOf": [
        object_schema(
            source=SOURCE, source_revision=SOURCE_REVISION,
            status={"enum": ["verified", "incomplete"]},
            space_types={"type": "integer", "minimum": 1},
            missing_ids={"type": "array", "items": {"type": "string"}},
            net_m2={"type": ["number", "null"], "minimum": 0},
            known_net_m2={"type": "number", "minimum": 0},
        ),
        object_schema(
            source=SOURCE, source_revision=SOURCE_REVISION, status={"const": "issues_found"},
            error=AREA_ERROR,
        ),
    ]
}


def review_schedule(read, key, revision):
    try:
        return check_schedule(read, key, revision)
    except ToolError as error:
        if error.code not in AREA_FINDINGS:
            raise
        return {"source": key, "source_revision": revision, "status": "issues_found",
                "error": {"code": error.code, "message": str(error), "affected_entities": list(error.affected_entities)}}


def verify_report(report, read):
    reviews = report["reviews"]
    if len({row["source"] for row in reviews}) != len(reviews):
        raise ToolError("invalid_artifact", "Area report must contain each source once")
    for row in reviews:
        try:
            expected = review_schedule(read, row["source"], row["source_revision"])
        except ToolError as error:
            raise ToolError("invalid_artifact", str(error)) from error
        # Older reports predate the separate affected-entity field.
        if "error" in row and "affected_entities" not in row["error"] and "error" in expected:
            expected["error"].pop("affected_entities", None)
        if row != expected:
            raise ToolError("invalid_artifact", f"Area report differs from the check of {row['source']}")


AREA_REPORT = Artifact(
    object_schema(reviews={"type": "array", "minItems": 1, "maxItems": len(SCHEDULES), "items": AREA_REVIEW_ROW}),
    verify_report,
    lambda value: [(row["source"], row["source_revision"]) for row in value["reviews"]],
)


def publish_area_report(args, read):
    return {"reviews": [review_schedule(read, key, revision) for key, revision in args["sources"].items()]}


PUBLISH_AREA_REVIEW = Tool(
    "publish_area_review", "Review the requested schedule revisions and save the complete report. "
    "Read the current area_review_report revision and pass it as expected_revision (0 if missing). "
    "Use when authorized to publish a report. Returns the saved report reference.",
    object_schema(sources={"type": "object", "properties": dict.fromkeys(SCHEDULES, SOURCE_REVISION),
                           "minProperties": 1, "additionalProperties": False,
                           "description": "Map each schedule key in scope to its current revision."},
                  expected_revision=REVISION),
    publish_area_report, publishes=AREA_REPORT_KEY,
)
