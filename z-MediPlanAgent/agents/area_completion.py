"""Review and delivery standards for versioned net-area work."""

from jsonschema import Draft202012Validator

from core.artifacts import byte_size
from core.completion import CompletionCheck, CompletionStandard
from core.feedback import IssueFeedback, issue_id
from core.revision import compare_revisions
from core.runtime import ToolError, object_schema
from tools.area import AREA_MEMO, SCHEDULES
from tools.area_report import AREA_FINDINGS, AREA_REPORT, AREA_REPORT_KEY, PUBLISH_AREA_REVIEW, review_schedule


SCHEDULE_SCOPE = object_schema(schedules={
    "type": "array", "items": {"enum": list(SCHEDULES)}, "minItems": 1, "uniqueItems": True,
})
REPORT_VALIDATOR = Draft202012Validator(AREA_REPORT.schema)


def check_review(context):
    schedules = context.scope["schedules"]
    current = context.read([*SCHEDULES, AREA_REPORT_KEY])
    report_revision, report = current[AREA_REPORT_KEY]
    reviewed, evidence = {}, {}
    for item in context.evidence:
        if item["tool"] == PUBLISH_AREA_REVIEW.name:
            ref = item.get("artifact")
            if report_revision and ref == {"key": AREA_REPORT_KEY, "revision": report_revision}:
                if any(row["source_revision"] != current[row["source"]][0] for row in report["reviews"]):
                    continue
                for row in report["reviews"]:
                    key = row["source"]
                    if key in schedules and row["source_revision"] == current[key][0]:
                        review = {name: value for name, value in row.items() if name != "missing_ids"}
                        if "missing_ids" in row:
                            review["missing_count"] = len(row["missing_ids"])
                        reviewed[key] = review | {"report": ref}
                        evidence[key] = item
            continue
        if item["tool"] != "check_area":
            continue
        key = item["arguments"]["schedule"]
        revision = item["arguments"]["expected_revision"]
        if key not in schedules or current[key][0] != revision:
            continue
        receipt = item["receipt"]
        if receipt["ok"]:
            data = receipt["data"]
            if (data["source"], data["source_revision"]) == (key, revision):
                if "missing_ids" in data and byte_size(data) > 4_000:
                    missing = data["missing_ids"]
                    data = {name: value for name, value in data.items() if name != "missing_ids"}
                    data.update(missing_count=len(missing), missing_ids_sample=missing[:5])
                reviewed[key] = data
                evidence[key] = item
        elif receipt["error"]["code"] in AREA_FINDINGS:
            reviewed[key] = {"source": key, "source_revision": revision, "status": "issues_found",
                             "error": receipt["error"]}
            evidence[key] = item
    missing = [f"{key} (revision {current[key][0]})" for key in schedules if key not in reviewed]
    if missing:
        return CompletionCheck("Missing current area review evidence for " + ", ".join(missing))
    findings, revisions = review_feedback(context, current, reviewed, evidence)
    result = {"reviews": [reviewed[key] for key in schedules]}
    if findings:
        result["feedback"] = findings
    if revisions:
        result["revisions"] = revisions
    return CompletionCheck(result=result)


def observation(row):
    key = row["source"]
    if row["status"] == "verified":
        check, entities, identity = None, (), ()
    elif row["status"] == "incomplete":
        check, entities, identity = "missing_area_inputs", row["missing_ids"], ()
    else:
        error = row["error"]
        check = error["code"]
        entities = error.get("affected_entities", ())
        identity = (error["message"],)
    return {"ref": {"key": key, "revision": row["source_revision"]}, "check": check,
            "issues": {issue_id(key, check, identity)} if check else set(),
            "details": set(entities), "count": len(entities) or int(check is not None)}


def review_feedback(context, current, reviewed, evidence):
    findings: list[IssueFeedback] = []
    revisions = []
    for key, review in reviewed.items():
        row = review_schedule(lambda keys: {name: current[name] for name in keys}, key, current[key][0])
        latest = observation(row)
        prior = [observation(item) for _, report in context.published_history(AREA_REPORT_KEY, key, current[key][0])
                 if REPORT_VALIDATOR.is_valid(report) for item in report["reviews"] if item["source"] == key]
        comparison = compare_revisions(latest, prior)
        if comparison:
            revisions.append(comparison)
        if latest["check"]:
            proof = evidence[key]
            refs = [latest["ref"]]
            if "report" in review:
                refs.append(review["report"])
            findings.append({
                "issue_id": next(iter(latest["issues"])), "source_agent": proof["agent"],
                "artifact_refs": refs, "affected_entities": sorted(latest["details"]) if latest["count"] <= 8 else [],
                "affected_count": latest["count"], "severity": "blocking", "suggested_agent": "analyst",
                "status": "stalled" if comparison and comparison["status"] == "stalled" else "open",
                "evidence": {"check": latest["check"], "tool": proof["tool"], "call_id": proof["call_id"],
                             "task_id": proof.get("task_id")},
            })
    return findings, revisions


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
