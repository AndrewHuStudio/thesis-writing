"""Calculate requested schedule totals and validate a current area memo."""

from jsonschema import Draft202012Validator

from core.artifacts import byte_size
from core.completion import CompletionCheck, CompletionStandard
from core.feedback import issue_id
from core.runtime import ToolError, object_schema
from tools.area import AREA_MEMO, SCHEDULES


SCHEDULE_SCOPE = object_schema(
    schedules={
        "type": "array",
        "items": {"enum": list(SCHEDULES)},
        "minItems": 1,
        "uniqueItems": True,
    }
)


def calculate(context):
    schedules = context.scope["schedules"]
    current = context.read(schedules)
    totals, evidence = {}, {}
    for item in context.evidence:
        if item["agent"] != "analyst":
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
                totals[key] = data
                evidence[key] = item
        elif receipt["error"]["code"] in ("invalid_schedule", "duplicate_space"):
            totals[key] = {
                "source": key,
                "source_revision": revision,
                "status": "issues_found",
                "error": receipt["error"],
            }
            evidence[key] = item
    missing = [f"{key} (revision {current[key][0]})" for key in schedules if key not in totals]
    if missing:
        return CompletionCheck("Missing current area calculations for " + ", ".join(missing))
    feedback = []
    for key, row in totals.items():
        if row["status"] == "verified":
            continue
        proof = evidence[key]
        error = row.get("error", {})
        code = error.get("code", "missing_area_inputs")
        affected = row.get("missing_ids", row.get("missing_ids_sample", error.get("affected_entities", [])))
        feedback.append(
            dict(
                issue_id=issue_id(key, code, ()),
                source_agent=proof["agent"],
                artifact_refs=[dict(key=key, revision=row["source_revision"])],
                affected_entities=affected[:8],
                affected_count=row.get("missing_count", len(affected)),
                severity="blocking",
                suggested_agent="analyst",
                status="open",
                evidence=dict(
                    check=code, tool="check_area", call_id=proof["call_id"], task_id=proof.get("task_id")
                ),
            )
        )
    return CompletionCheck(result=dict(totals=[totals[k] for k in schedules], feedback=feedback))


def check_delivery(context):
    schedules = context.scope["schedules"]
    current = context.read(["area_memo", *schedules])
    revision, memo = current["area_memo"]
    writes = (item for item in context.evidence if item["tool"] == "write_state" and item["receipt"]["ok"])
    if not revision or not any(
        item["receipt"]["data"] == {"key": "area_memo", "revision": revision}
        and item["arguments"]["value"] == memo
        for item in writes
    ):
        return CompletionCheck("Missing a successful write of the current area_memo revision in this task")
    if not Draft202012Validator(AREA_MEMO.schema).is_valid(memo):
        return CompletionCheck("The saved area_memo does not satisfy the current artifact schema")
    if memo["source"] not in schedules:
        return CompletionCheck(
            "The saved area_memo source is outside the task scope: " + ", ".join(schedules)
        )
    try:
        AREA_MEMO.validate(memo, lambda keys: {key: current[key] for key in keys})
    except ToolError as error:
        return CompletionCheck(str(error))
    return CompletionCheck(
        result={
            "artifact": {
                "key": "area_memo",
                "revision": revision,
                "source": memo["source"],
                "source_revision": memo["source_revision"],
                "net_m2": memo["net_m2"],
            }
        }
    )


AREA_ANALYSIS = CompletionStandard(
    "Compute current net areas for the requested schedules. Report missing values.",
    SCHEDULE_SCOPE,
    calculate,
    read_only=lambda scope: True,
)
AREA_DELIVERY = CompletionStandard(
    "Save an area_memo in this task using a verified current revision of any one allowed schedule. "
    "The write validator recalculates the area and the completion check verifies the saved revision.",
    SCHEDULE_SCOPE,
    check_delivery,
)
