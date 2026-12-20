"""Specialist review scopes share a role but have distinct evidence requirements."""

from core.completion import CompletionCheck, CompletionStandard
from agents.area_completion import AREA_REVIEW
from tools.reviewer.recheck import comparison, coverage, feedback, shared_distance
from tools.reviewer.publication import REPORT_KEY, REVIEW_FLOOR, SCOPE


def check_floor(context):
    version, report = context.read([REPORT_KEY])[REPORT_KEY]
    ref = {"key": REPORT_KEY, "revision": version}
    if not report or report["sources"]["floor_layout"] != context.scope["floor_revision"] or not any(
        r["agent"] == "reviewer" and r["tool"] == REVIEW_FLOOR.name and r["receipt"]["ok"]
        and r.get("artifact") == ref for r in context.evidence
    ):
        return CompletionCheck("Reviewer must publish a report for the requested floor in this task")
    current = context.read(list(report["sources"]))
    if any(current[k][0] != v for k, v in report["sources"].items()):
        return CompletionCheck("Sources changed. Recheck the current floor before delivery.")
    result = dict(artifact=ref, sources=report["sources"], indoor=report["indoor"],
                  not_evaluated=report["not_evaluated"], skipped=len(report["skipped"]),
                  findings=len(report["issues"]), unverified=report["unverified"])
    result["coverage"] = coverage(report)
    result["shared_m"] = shared_distance(report)
    result["feedback"] = list(feedback(report, ref))[:5]
    earlier = context.published_history(REPORT_KEY, "floor_layout", report["sources"]["floor_layout"])
    if earlier:
        old, prior = earlier[0]
        result["comparison"] = comparison(prior, report) | {"beforeReport": old}
    return CompletionCheck(result=result)


FLOOR_REVIEW = CompletionStandard(
    "Delegate current floor_revision to Reviewer for review_floor_layout. Review completion is not approval.",
    SCOPE, check_floor,
)
REVIEW = CompletionStandard(
    AREA_REVIEW.description + " For floor_revision publish a current review_floor_layout report.",
    {"oneOf": [AREA_REVIEW.scope_schema, SCOPE]},
    lambda c: AREA_REVIEW.check(c) if "schedules" in c.scope else check_floor(c),
)
