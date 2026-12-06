"""Check that a requirements task actually delivered the current design brief."""

from core.artifacts import validate_value
from core.completion import CompletionCheck, CompletionStandard
from core.tools import ToolError, object_schema
from tools.design_brief import AREA, BRIEF_KEY, COUNT, DESIGN_BRIEF, IDENTIFIER, PUBLISH_BRIEF, entries
from tools.design_brief_draft import PROMOTE_BRIEF
from tools.requirements_analysis import REPORT_ANALYSIS


TASK_TYPE = "requirements"
ROOM_INPUT = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "room_id": IDENTIFIER, "name": {"type": "string", "minLength": 1, "maxLength": 120},
        "count": COUNT, "unit_net_m2": AREA,
    },
    "allOf": [
        {"anyOf": [{"required": ["room_id"]}, {"required": ["name"]}]},
        {"anyOf": [{"required": ["count"]}, {"required": ["unit_net_m2"]}]},
    ],
}
SCOPE = object_schema(operation={"enum": ["analyze", "draft", "revise"]},
                      confirmed_site_m2=AREA, confirmed_rooms=entries(ROOM_INPUT, 1))
SCOPE["required"] = ["operation"]


def check_confirmed_inputs(scope, brief):
    area = brief["site"]["site_m2"]
    if "confirmed_site_m2" in scope and (area["value"], area["status"]) != (
        scope["confirmed_site_m2"], "user_confirmed"
    ):
        return "The design brief must preserve the confirmed site area"
    for expected in scope.get("confirmed_rooms", ()):
        identity_key = "id" if "room_id" in expected else "name"
        identity = expected.get("room_id", expected.get("name"))
        matching = [room for room in brief["rooms"] if room[identity_key] == identity]
        if len(matching) != 1:
            return f"Expected exactly one room entry for confirmed requirements: {identity}"
        for field in ("count", "unit_net_m2"):
            value = matching[0][field]
            if field in expected and (value["value"], value["status"]) != (expected[field], "user_confirmed"):
                return f"Room {identity} must preserve its confirmed {field}"
    return None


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
    publications = [item for item in context.evidence if item["agent"] == "analyst"
                    and item["tool"] in (PUBLISH_BRIEF.name, PROMOTE_BRIEF.name) and item.get("artifact")]
    current = any(item["artifact"] == ref and (draft or item["arguments"]["expected_revision"] > 0)
                  for item in publications)
    if not current or (draft and not any(item["arguments"]["expected_revision"] == 0 for item in publications)):
        return CompletionCheck("Missing an Analyst publication of the current design brief for this operation")
    try:
        validate_value(BRIEF_KEY, DESIGN_BRIEF, brief, context.read)
    except ToolError as error:
        return CompletionCheck(str(error))
    if brief["project_revision"] not in (None, state["project"][0]):
        return CompletionCheck("The project conditions changed after this brief was published")
    if reason := check_confirmed_inputs(context.scope, brief):
        return CompletionCheck(reason)
    return CompletionCheck(result={"artifact": ref, "open_question_count": len(brief["open_questions"])})


REQUIREMENTS = CompletionStandard(
    "For analyze, the Analyst returns structured professional findings via report_requirements_analysis. "
    "For draft or revise, the Analyst must publish the current design brief during this task. "
    "Reports and briefs can include unresolved questions; this check does not verify regulatory compliance.",
    SCOPE, check_requirements,
    read_only=lambda scope: scope["operation"] == "analyze",
)
