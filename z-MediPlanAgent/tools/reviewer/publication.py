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


FIND_ISSUES = "find_floor_issues"


def locations(report):
    """Keep the issue's original index for a direct read_artifact path, including after filtering."""
    targets = {r["id"]: r["target"] for r in report["routes"]}
    rooms = {r["id"]: r["name"] for r in report["rooms"]}
    for index, issue in enumerate(report["issues"]):
        ids = sorted(set(issue["roomIds"]) | {targets[r] for r in issue["routeIds"]})
        yield dict(index=index, rooms={k: rooms.get(k, k) for k in ids},
                   **{k: issue[k] for k in ("id", "code", "owner", "severity", "routeIds", "entryIds", "bounds")})


def find_issues(store, args):
    version, report, stale = store.describe([REPORT_KEY])[REPORT_KEY]
    if not report or stale or version != args["revision"]:
        raise ToolError("stale_dependency", "Supply the current verified report revision")
    start = args.get("offset", 0)
    rows = [row for row in locations(report)
            if all(k not in args or args[k] == row[k] for k in ("owner", "code"))
            and ("room_id" not in args or args["room_id"] in row["rooms"])]
    return dict(artifact=dict(key=REPORT_KEY, revision=version), sources=report["sources"],
                count=len(rows), items=rows[start:start+8], next_offset=start+8 if start+8 < len(rows) else None)


def issue_tool(store):
    text = {"type": "string", "minLength": 1, "maxLength": 120}
    params = object_schema(revision=POSITIVE_REVISION, owner=text, code=text, room_id=text, offset=REVISION)
    params["required"] = ["revision"]
    return Tool(FIND_ISSUES, "Filter measured findings by code, owner or room ID. For geometry use "
                "read_artifact on floor_review_report path [issues,index].", params, lambda args: find_issues(store, args), observation=True)
