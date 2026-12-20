"""Bind both specialist and overall completion to actual current design evidence."""

from core.completion import CompletionCheck, CompletionStandard
from core.tools import object_schema
from tools.design_brief import ROOM_INPUT, check_confirmed_inputs, entries
from tools.design_issues import ISSUES_KEY
from tools.layout_contract import CURRENT_KEYS, LAYOUT_KEY, layout_dependencies
from tools.layout07 import EXPLORE, REALIZE, KEY as OPTIONS_KEY, SOURCE
from tools.layout_tools import GENERATE, INSPECT, MEASURE, PIN, PUBLISH, REPAIR, STUDY_KEY


def check(context, lead):
    if not lead and context.scope["operation"] == "explore":
        state = context.read([OPTIONS_KEY, "project", "design_brief"])
        version, options = state[OPTIONS_KEY]
        ref = {"key": OPTIONS_KEY, "revision": version}
        if not options or not options["comparison"] or not any(
            item["agent"] == "layout" and item["tool"] == EXPLORE.name and item["receipt"]["ok"]
            and item.get("artifact") == ref for item in context.evidence
        ):
            return CompletionCheck("Need current, measured joint options from Layout")
        if any(options[key] != context.scope[key] for key in SOURCE) or (
            state["project"][0] != options["project_revision"]
            or state["design_brief"][0] != options["brief_revision"]
        ):
            return CompletionCheck("Options have changed sources")
        return CompletionCheck(result={"artifact": ref, "advisory": True, "count": len(options["comparison"])})
    state = context.read([*CURRENT_KEYS, ISSUES_KEY, LAYOUT_KEY])
    revision, floor = state[LAYOUT_KEY]
    if (floor or {}).get("schema_version") == 2:
        return CompletionCheck("A linked ground floor requires Layout operation=compose with organization_revision. "
                               "Return the saved references to Lead. Do not repeat the issued geometry.")
    binding = (floor or {}).get("delivery")
    if not binding or not binding.get("checks", {}).get("eligible"):
        return CompletionCheck("Missing an eligible versioned floor_layout")
    sources = dict(layout_dependencies(floor))
    if any(state[k][0] != r for k, r in sources.items()):
        return CompletionCheck("Upstream changes require regeneration and remeasurement")
    for key in PIN:
        actual = floor["site"][key] if key == "project_revision" else floor[key]
        if context.scope.get(key, actual) != actual:
            return CompletionCheck(f"The assignment pins a different {key}")
    if reason := check_confirmed_inputs(context.scope, state["design_brief"][1]):
        return CompletionCheck(reason)
    ref = {"key": LAYOUT_KEY, "revision": revision}
    study = {"key": STUDY_KEY, "revision": binding["study_revision"]}
    evidence = [r for r in context.evidence if r["receipt"]["ok"]]
    layout = [r for r in evidence if r["agent"] == "layout"]
    if not any(r["tool"] in (GENERATE.name, REPAIR.name, REALIZE.name) and r.get("artifact") == study for r in layout):
        return CompletionCheck("Missing a Layout generation or revision in this task")
    if not any(
        r["tool"] == INSPECT
        and r["arguments"]["study_revision"] == study["revision"]
        and any(
            c.get("assessment_sha256") == binding["assessment_sha256"]
            and c["candidate"] == binding["candidate"]
            for c in r["receipt"]["data"]["alternatives"]
        )
        for r in layout
    ):
        return CompletionCheck("Layout must inspect the selected candidate measurements")
    if not any(r["tool"] == PUBLISH.name and r.get("artifact") == ref for r in layout):
        return CompletionCheck("Missing a current Layout delivery in this task")
    if context.scope["operation"] == "revise" and revision < 2:
        return CompletionCheck("Revision requires a previous geometry version")
    for agent in ("layout", "lead") if lead else ("layout",):
        if not any(
            r["tool"] == MEASURE
            and r["agent"] == agent
            and r["arguments"]["revision"] == revision
            and r["receipt"]["data"]["assessment_sha256"] == binding["assessment_sha256"]
            for r in evidence
        ):
            return CompletionCheck(f"{agent} must call {MEASURE} for floor_layout revision {revision}")
    for issue in (state[ISSUES_KEY][1] or {}).get("issues", {}).values():
        if (
            issue["source_agent"] == "layout"
            and issue["severity"] == "blocking"
            and issue["status"] != "resolved"
        ):
            return CompletionCheck(
                f"Layout must recheck blocking issue {issue['issue_id']} on the revised design"
            )
    return CompletionCheck(
        result={
            "artifact": ref,
            "sources": sources,
            "study": study,
            "assessment_sha256": binding["assessment_sha256"],
            **binding["checks"],
        }
    )


OPERATION = {"enum": ["design", "revise"]}
LAYOUT_COMPLETION = CompletionStandard(
    "Explore produces measured options only. For delivery, generate or revise, inspect, publish and measure. "
    "finish blocked when unable to deliver. Verify outstanding blocking issues after repair.",
    {"anyOf": [object_schema(operation=OPERATION, **PIN),
               object_schema(operation={"const": "explore"}, **SOURCE)]},
    lambda context: check(context, False),
)
DELIVERY = CompletionStandard(
    "Deliver a verified floor_layout. Delegate Layout with current source revisions. Lead must independently "
    "call measure_floor_layout before completing. Brief or topology alone is insufficient.",
    object_schema(operation=OPERATION, confirmed_rooms=entries(ROOM_INPUT, 1)) | {"required": ["operation"]},
    lambda context: check(context, True),
)
