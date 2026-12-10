"""Avoid immediately repeating work that already failed validation or delivered."""

import json

from .continuity import current_references
from .model import decode
from .tools import ToolError


def reject_repeat(store, state, call):
    messages = state["messages"]
    if state["steps"] < 2 or len(messages) - state.get("task_start", 0) < 3:
        return
    prior, receipt, _ = messages[-3:]
    calls = prior.get("tool_calls", [])
    if len(calls) != 1 or receipt.get("tool_call_id") != calls[0]["id"]:
        return
    previous, current = calls[0]["function"], call["function"]
    if previous["name"] != current["name"]:
        return
    try:
        args = decode(current["arguments"])
        same = json.dumps(decode(previous["arguments"]), sort_keys=True) == json.dumps(args, sort_keys=True)
    except (ValueError, RecursionError):
        args = None
        same = previous["arguments"] == current["arguments"]
    if not same:
        return
    result = decode(receipt["content"])
    if result.get("context_preview"):
        return
    error = result.get("error", {})
    if error.get("retry_unchanged") is False:
        if error["code"] == "repeated_tool_error":
            raise ToolError("repetition_stalled", error["message"],
                            affected_entities=error.get("affected_entities", ()))
        message = f"{error['message']} Change the rejected arguments before retrying."
        raise ToolError("repeated_tool_error", message, affected_entities=error.get("affected_entities", ()),
                        retry_unchanged=False)
    data = result.get("data", {})
    if (current["name"] == "delegate" and result["ok"] and isinstance(args, dict) and "resume_from" not in args
            and data["status"] == "completed" and data["artifacts"]):
        _, changed = current_references(store, data["artifacts"], [ref["key"] for ref in data["artifacts"]])
        if not changed:
            raise ToolError("duplicate_assignment", f"Use the current artifact references from assignment "
                            f"{data['task_id']}. Provide the new objective if more work is needed.",
                            retry_unchanged=False)
