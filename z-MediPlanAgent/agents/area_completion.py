"""Review and delivery standards for versioned net-area work."""

from jsonschema import Draft202012Validator

from core.completion import CompletionCheck, CompletionStandard
from core.runtime import ToolError, object_schema
from tools.area import AREA_MEMO, SCHEDULES
from tools.area_report import AREA_FINDINGS, AREA_REPORT_KEY, PUBLISH_AREA_REVIEW


SCHEDULE_SCOPE = object_schema(schedules={
    "type": "array", "items": {"enum": list(SCHEDULES)}, "minItems": 1, "uniqueItems": True,
})


def check_review(context):
    schedules = context.scope["schedules"]
    current = context.read([*schedules, AREA_REPORT_KEY])
    report_revision, report = current[AREA_REPORT_KEY]
    reviewed = {}
    for item in context.evidence:
        if item["tool"] == PUBLISH_AREA_REVIEW.name:
            ref = item.get("artifact")
            if report_revision and ref == {"key": AREA_REPORT_KEY, "revision": report_revision}:
                for row in report["reviews"]:
                    key = row["source"]
                    if key in schedules and row["source_revision"] == current[key][0]:
                        review = {name: value for name, value in row.items() if name != "missing_ids"}
                        if "missing_ids" in row:
                            review["missing_count"] = len(row["missing_ids"])
                        reviewed[key] = review | {"report": ref}
            continue
        if item["tool"] != "check_area":
            continue
        key = item["arguments"]["schedule"]
        revision = item["arguments"]["expected_revision"]
        if key not in current or current[key][0] != revision:
            continue
        receipt = item["receipt"]
        if receipt["ok"]:
            data = receipt["data"]
            if (data["source"], data["source_revision"]) == (key, revision):
                reviewed[key] = data
        elif receipt["error"]["code"] in AREA_FINDINGS:
            reviewed[key] = {"source": key, "source_revision": revision, "status": "issues_found",
                             "error": receipt["error"]}
    missing = [f"{key} (revision {current[key][0]})" for key in schedules if key not in reviewed]
    if missing:
        return CompletionCheck("Missing current area review evidence for " + ", ".join(missing))
    return CompletionCheck(result={"reviews": [reviewed[key] for key in schedules]})


def check_delivery(context):
    schedules = context.scope["schedules"]
    current = context.read(["area_memo", *schedules])
    revision, memo = current["area_memo"]
    writes = (item for item in context.evidence
              if item["tool"] == "write_state" and item["receipt"]["ok"])
    if not revision or not any(item["receipt"]["data"] == {"key": "area_memo", "revision": revision}
                               and item["arguments"]["value"] == memo for item in writes):
        return CompletionCheck("Missing a successful write of the current area_memo revision in this task")
    if not Draft202012Validator(AREA_MEMO.schema).is_valid(memo):
        return CompletionCheck("The saved area_memo does not satisfy the current artifact schema")
    if memo["source"] not in schedules:
        return CompletionCheck("The saved area_memo source is outside the task scope: " + ", ".join(schedules))
    try:
        AREA_MEMO.validate(memo, lambda keys: {key: current[key] for key in keys})
    except ToolError as error:
        return CompletionCheck(str(error))
    return CompletionCheck(result={"artifact": {"key": "area_memo", "revision": revision,
                                                "source": memo["source"], "source_revision": memo["source_revision"],
                                                "net_m2": memo["net_m2"]}})


AREA_REVIEW = CompletionStandard(
    "Produce current review evidence through check_area or publish_area_review for every scoped schedule. "
    "Findings and incomplete inputs can be "
    "valid review outcomes; they do not establish that the plan passed review.",
    SCHEDULE_SCOPE, check_review,
)
AREA_DELIVERY = CompletionStandard(
    "Save an area_memo in this task using a verified current revision of any one allowed schedule. "
    "The write validator recalculates the area and the completion check verifies the saved revision.",
    SCHEDULE_SCOPE, check_delivery,
)
