"""Explicit, version-bound review of a previously published simulated programme."""
from dataclasses import replace
from functools import partial

from core.continuity import preceding_assignment
from core.runtime import Runtime
from core.tools import SHORT_TEXT, ToolError, object_schema
from layout_engine.validation import fingerprint
from tools.group_brief import BRIEF, FLOOR, POS, PROGRAM, PROJECT


def delegate(tool):
    fields = dict(tool.parameters["properties"])
    fields["revise_brief"] = object_schema(
        brief_revision=POS, project_revision=POS, reason=SHORT_TEXT
    )
    return replace(
        tool, parameters=tool.parameters | {"properties": fields},
        description=tool.description + " 续接未完成的 Analyst 委派时，只有明确要求修改已发布的策划才附"
        " revise_brief，填写当前任务书、委托版本和具体原因，同时给出 resume_from。普通续接仅复核已有版本。",
    )


def check_base(read, intent):
    values = read([PROJECT, BRIEF, FLOOR])
    p, project = values[PROJECT]
    n, brief = values[BRIEF]
    if values[FLOOR][0]:
        raise ToolError("published", "已有正式选案，不能在原策划委派中修改。")
    if (not brief or not project or p != intent["project_revision"] or n != intent["brief_revision"]
            or brief["sources"] != {PROJECT: p} or not project.get("commission09")
            or brief.get("proposed", {}).get("source") != fingerprint(project)):
        raise ToolError("stale_source", "委托、任务书版本或来源已变化，请复核当前依据。")


def assignment(store, state, args):
    if "revise_brief" not in args:
        return {}
    intent = args["revise_brief"]
    if (state["agent"] != "lead" or state.get("completion_type") != "ground_delivery"
            or state["completion_scope"]["operation"] != "design" or args["agent"] != "analyst"
            or not args.get("resume_from")):
        raise ToolError("invalid_revision", "只有 Lead 可以授权续接当前未完成的 Analyst 策划。")
    previous = preceding_assignment(state, args)
    if previous["read_only"] or previous["scope"] != {"operation": "program"}:
        raise ToolError("invalid_revision", "原委派没有策划写入权限。")
    ref = {"key": BRIEF, "revision": intent["brief_revision"]}
    versions = store.describe([BRIEF, PROJECT, FLOOR])
    n, latest, stale = versions[BRIEF]
    # Re-entering an interrupted child after its Store transaction committed must
    # not turn the original delegation into an unrelated stale write.
    call = state["messages"][-1]["tool_calls"][0]
    link = intent | {"assignment": Runtime.operation_id(state, call)}
    replay = (n == intent["brief_revision"] + 1 and latest.get("revision_link") == link
              and versions[PROJECT][0] == intent["project_revision"] and not versions[FLOOR][0])
    if not replay:
        check_base(store.read, intent)
    if stale or not any(
        e.get("artifact") == ref and e["tool"] == PROGRAM.name and e["agent"] == "analyst"
        and e["receipt"]["ok"] for e in previous["publications"]
    ):
        raise ToolError("stale_source", "原委派没有本版有效的策划发布回执。")
    return {"revise_brief": intent}


def grant(state):
    handoff = state.get("handoff_context") or {}
    if (state["agent"] == "analyst" and state.get("parent_task_id")
            and handoff.get("source_task_id") == state["parent_task_id"] and handoff.get("resume_from")
            and state.get("completion_type") == "requirements"
            and state.get("completion_scope") == {"operation": "program"}
            and not state.get("delegation_read_only")):
        return handoff.get("revise_brief")
    return None


def for_completion(state):
    # Keep all history in the checkpoint. A revision must have its own new publication.
    intent = grant(state)
    if not intent:
        return state
    target = {"key": BRIEF, "revision": intent["brief_revision"] + 1}
    return state | {"evidence": [
        e for e in state.get("evidence", ())
        if e["tool"] != PROGRAM.name or (
            e.get("task_id") == state["task_id"] and e.get("artifact") == target
        )
    ]}


def revised(run, intent, child, args, read):
    # Store.publish has already checked the operation identity and expected_revision
    # under its transaction. Read the commission again under the same lock.
    check_base(read, intent)
    return run(args, read) | {"revision_link": intent | {"assignment": child}}


def constrain(store, state, tools):
    tool = tools.get(PROGRAM.name)
    if tool is None:
        return
    intent = grant(state)
    n, _, stale = store.describe([BRIEF])[BRIEF]
    base = intent["brief_revision"] if intent else 0
    last = (state.get("messages") or [{}])[-1]
    executing = last.get("role") == "assistant" and any(
        call["function"]["name"] == PROGRAM.name for call in last.get("tool_calls", ())
    )
    # A crash after commit may leave a pending execute node. Route the exact same
    # operation through Store.publish so it can return its receipt without a second write.
    if (n != base or stale) and not (intent and executing):
        tools.pop(PROGRAM.name)
        return
    fields = dict(tool.parameters["properties"])
    fields["expected_revision"] = {"const": base, "type": "integer"}
    if intent:
        fields["project_revision"] = {"const": intent["project_revision"], "type": "integer"}
    tools[PROGRAM.name] = replace(
        tool, parameters=tool.parameters | {"properties": fields},
        run=partial(revised, tool.run, intent, state["task_id"]) if intent else tool.run,
    )
