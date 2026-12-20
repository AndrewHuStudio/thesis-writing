"""Only a Reviewer tool can publish the independently measured report."""

from core.artifacts import Artifact
from core.tools import REVISION, Tool, ToolError, object_schema
from tools.layout_contract import POSITIVE_REVISION
from tools.layout_geometry.audit import fingerprint
from .floor import build_report

REPORT_KEY = "floor_review_report"
SCOPE = object_schema(floor_revision=POSITIVE_REVISION)


def validate(report, read):
    expected = build_report(dict(floor_revision=report["sources"]["floor_layout"]), read)
    if fingerprint(report) != fingerprint(expected):
        raise ToolError("invalid_floor_review", "Review differs from current measured paths")


REPORT = Artifact(
    {"type": "object", "required": ["sources", "method", "routes", "rooms", "indoor", "issues",
                                    "not_evaluated", "skipped", "unverified", "planId"],
     "properties": {"sources": {"type": "object", "required": ["floor_layout"],
                                "additionalProperties": POSITIVE_REVISION},
                    "routes": {"type": "array"}, "issues": {"type": "array"}}},
    validate, lambda report: list(report["sources"].items()),
)
REVIEW_FLOOR = Tool(
    "review_floor_layout",
    "Independently measure current floor_layout journeys through verified doors. Publish floor_review_report. "
    "Use current floor_revision and expected_revision of the report (0 if absent).",
    object_schema(floor_revision=POSITIVE_REVISION, expected_revision=REVISION),
    build_report, publishes=REPORT_KEY,
)
