"""Versioned specialist feedback and rechecks, independent of artifact lineage."""

from core.artifacts import Artifact
from core.feedback import issue_id
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema


ISSUES_KEY = "design_issues"
REPORT_ISSUE = "report_design_issue"
VERIFY_ISSUE = "verify_design_issue"
ISSUE_ID = {"type": "string", "pattern": "^[0-9a-f-]{36}$"}
ISSUE_IDS = {"type": "array", "items": ISSUE_ID, "minItems": 1, "maxItems": 10, "uniqueItems": True}
REF = object_schema(key=SHORT_TEXT | {"maxLength": 80}, revision=REVISION | {"minimum": 1})
REFS = {"type": "array", "items": REF, "minItems": 1, "maxItems": 5, "uniqueItems": True}
NOTE = SHORT_TEXT | {"maxLength": 1000}
ENTITIES = {"type": "array", "items": SHORT_TEXT | {"maxLength": 100},
            "minItems": 1, "maxItems": 20, "uniqueItems": True}
OUTCOME = {"enum": ["resolved", "persists", "unverified"]}
FINDING = {"category": {"enum": ["missing_function", "conflicting_requirements", "configuration", "constraint", "other"]},
           "rule_id": SHORT_TEXT | {"maxLength": 80}, "affected_entities": ENTITIES,
           "severity": {"enum": ["blocking", "warning", "info"]}, "artifact_refs": REFS,
           "evidence": object_schema(observation=NOTE, basis=NOTE, recommended_change=NOTE)}
VERIFICATION = object_schema(agent=SHORT_TEXT, artifact_refs=REFS, outcome=OUTCOME, evidence=NOTE)
ISSUE = object_schema(issue_id=ISSUE_ID, source_agent=SHORT_TEXT, suggested_agent=SHORT_TEXT,
                      affected_count=REVISION | {"minimum": 1}, status={"enum": ["open", "resolved"]},
                      **FINDING, verification={"anyOf": [VERIFICATION, {"type": "null"}]})
ISSUES = Artifact(object_schema(issues={"type": "object", "propertyNames": ISSUE_ID, "additionalProperties": ISSUE}))
ISSUE_RESPONSE = object_schema(issue_id=ISSUE_ID, artifact_refs=REFS, change=NOTE)
ISSUE_CHANGES = {"type": "array", "items": object_schema(issue_id=ISSUE_ID, change=NOTE), "maxItems": 10,
                 "description": "Use [] for ordinary publication; otherwise copy actual issue IDs from design_issues."}


def check_references(read, refs, allowed):
    expected = {row["key"]: row["revision"] for row in refs}
    if len(expected) != len(refs) or expected.keys() - set(allowed):
        raise ToolError("invalid_feedback_source", "Use distinct permitted artifact references for this operation")
    current = read(list(expected))
    if any(current[key][0] != revision for key, revision in expected.items()):
        raise ToolError("stale_feedback_source", "Read the current versions before recording an observation")
    return expected, current


def issue_records(read):
    _, journal = read([ISSUES_KEY])[ISSUES_KEY]
    return (journal or {}).get("issues", {})


def feedback_tools(*, agent, suggested_agents, source_keys, verify, report_name=REPORT_ISSUE, verify_name=VERIFY_ISSUE):
    def report(args, read):
        refs = sorted(args["artifact_refs"], key=lambda row: row["key"])
        payload = {key: args[key] for key in FINDING} | {"artifact_refs": refs}
        versions, _ = check_references(read, refs, source_keys)
        source = sorted(versions)
        identifier = issue_id(source, [agent, args["category"], args["rule_id"]], args["affected_entities"])
        records = issue_records(read)
        previous = records.get(identifier)
        if previous and sorted(previous["artifact_refs"], key=lambda row: row["key"]) == refs:
            raise ToolError("issue_already_reported", f"Issue {identifier} already records these observations")
        entry = payload | {"issue_id": identifier, "source_agent": agent, "suggested_agent": args["suggested_agent"],
                           "affected_count": len(args["affected_entities"]), "status": "open", "verification": None}
        return {"issues": records | {identifier: entry}}

    def recheck(args, read):
        records = issue_records(read)
        identifier = args["issue_id"]
        original = records.get(identifier)
        if original is None or original["source_agent"] != agent:
            raise ToolError("unknown_issue", "Read a reported issue assigned to this verification role")
        versions, current = check_references(read, args["artifact_refs"], source_keys)
        if any(versions.get(ref["key"], 0) < ref["revision"] for ref in original["artifact_refs"]):
            raise ToolError("incomplete_issue_recheck", "Recheck against the current versions of the reported sources")
        prior = {ref["key"]: ref["revision"] for ref in original["artifact_refs"]}
        if args["outcome"] == "resolved" and not any(revision > prior.get(key, 0) for key, revision in versions.items()):
            raise ToolError("unchanged_issue_sources", "Verify resolution against a changed or new design artifact")
        verify(args, current, read)
        result = {"agent": agent, **{key: args[key] for key in ("artifact_refs", "outcome", "evidence")}}
        if original["verification"] == result:
            raise ToolError("no_changes", "This verification already exists")
        status = "resolved" if args["outcome"] == "resolved" else "open"
        return {"issues": records | {identifier: original | {"status": status, "verification": result}}}

    return (
        Tool(report_name, "Record a specific design issue with observed versions, stable rule_id, affected IDs, "
             "professional basis and a recommended change. Use the current design_issues expected_revision (0 if "
             "absent). A report can be published even when the design deliverable is blocked. Read the issue by its "
             "ledger revision before sending it to the responsible role.",
             object_schema(expected_revision=REVISION, **FINDING,
                           suggested_agent={"enum": list(suggested_agents)}), report, publishes=ISSUES_KEY),
        Tool(verify_name, "Record an independent recheck of one issue against current revised artifacts. Supply "
             "the actual observed result and evidence. Use resolved only if the issue's stated condition was verified.",
             object_schema(expected_revision=REVISION, issue_id=ISSUE_ID, artifact_refs=REFS, outcome=OUTCOME,
                           evidence=NOTE), recheck, publishes=ISSUES_KEY),
    )


def issue_responses(changes, read, *, target, base_revision):
    records = issue_records(read)
    seen, response = set(), []
    for row in changes:
        identifier = row["issue_id"]
        issue = records.get(identifier)
        if not issue:
            raise ToolError("invalid_issue_response",
                            "This issue ID is not in design_issues. For ordinary publication omit issue_responses "
                            "or pass []; to answer a real issue, read its exact ID from design_issues.",
                            affected_entities=(identifier,), retry_unchanged=False, precondition="issue_not_registered")
        if identifier in seen:
            raise ToolError("invalid_issue_response", "An issue ID may be answered only once per publication.",
                            affected_entities=(identifier,), retry_unchanged=False, precondition="issue_answered_twice")
        if not any(ref["key"] == target and ref["revision"] <= base_revision for ref in issue["artifact_refs"]):
            raise ToolError("invalid_issue_response", "The issue must refer to the artifact being revised",
                            retry_unchanged=False, precondition="issue_source_mismatch")
        seen.add(identifier)
        response.append(row | {"artifact_refs": issue["artifact_refs"]})
    return response
