"""Check that a requirements task actually delivered the current design brief."""

from core.artifacts import validate_value
from core.completion import CompletionCheck, CompletionStandard
from core.tools import ToolError, object_schema
from tools.brief_areas import summarize_areas
from tools.design_brief import AREA, BRIEF_KEY, DESIGN_BRIEF, ROOM_INPUT, check_confirmed_inputs, entries
from tools.design_brief_draft import PUBLISH_BRIEF
from tools.ground_program import PROGRAM
from tools.design_issues import ISSUE_IDS
from tools.requirements_analysis import REPORT_ANALYSIS


TASK_TYPE = "requirements"
SCOPE = object_schema(operation={"enum": ["analyze", "draft", "revise", "program"]},
                      confirmed_site_m2=AREA, confirmed_rooms=entries(ROOM_INPUT, 1), respond_to_issue_ids=ISSUE_IDS)
SCOPE["required"] = ["operation"]


def check_requirements(context):
    if context.scope["operation"] == "analyze":
        report = next((item["receipt"]["data"] for item in reversed(context.evidence)
                       if item["agent"] == "analyst" and item["tool"] == REPORT_ANALYSIS.name
                       and item["receipt"]["ok"]), None)
        return (CompletionCheck(result={"analysis": report}) if report else
                CompletionCheck("Missing an Analyst analysis report for this task"))
    state = context.read([BRIEF_KEY, "project"])
    revision, brief = state[BRIEF_KEY]
    draft = context.scope["operation"] == "draft"
    ref = {"key": BRIEF_KEY, "revision": revision}
    # Resumed checkpoints can still contain receipts from the previous staged publisher.
    publications = [item for item in context.evidence if item["agent"] == "analyst"
                    and item["tool"] in (PUBLISH_BRIEF.name, PROGRAM.name, "publish_staged_design_brief")
                    and item.get("artifact")]
    linked = context.scope["operation"] == "program"
    if linked and not (brief or {}).get("ground_program"):
        return CompletionCheck("Use program_ground_floor for this linked ground programme. No manual draft.")
    current = any(item["artifact"] == ref and (draft or linked or item["arguments"]["expected_revision"] > 0)
                  for item in publications)
    if not current or (draft and not any(item["arguments"]["expected_revision"] == 0 for item in publications)):
        return CompletionCheck("Missing an Analyst publication of the current design brief for this operation")
    try:
        validate_value(BRIEF_KEY, DESIGN_BRIEF, brief, context.read)
        areas = summarize_areas(brief["rooms"])
    except ToolError as error:
        return CompletionCheck(str(error))
    if brief["project_revision"] not in (None, state["project"][0]):
        return CompletionCheck("The project conditions changed after this brief was published")
    if reason := check_confirmed_inputs(context.scope, brief):
        return CompletionCheck(reason)
    responses = brief.get("revision_feedback", [])
    if set(context.scope.get("respond_to_issue_ids", ())) - {row["issue_id"] for row in responses}:
        return CompletionCheck("Record the requested issue responses on the current formal brief")
    return CompletionCheck(result={"artifact": ref, "area_statistics": areas,
                                   "open_question_count": len(brief["open_questions"])})


REQUIREMENTS = CompletionStandard(
    "For program, publish design_brief with program_ground_floor then finish. No draft or separate report. "
    "For analyze, the Analyst returns structured professional findings via report_requirements_analysis. "
    "For draft or revise, the Analyst must publish the current design brief during this task. "
    "Reports and briefs can include unresolved questions; this check does not verify regulatory compliance.",
    SCOPE, check_requirements,
    read_only=lambda scope: scope["operation"] == "analyze",
)
