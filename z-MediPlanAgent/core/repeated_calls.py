"""Identify recurring rejection evidence without making a strategy decision."""

import json
from hashlib import sha256

from .context import PROTOCOL_REMINDER
from .continuity import current_references
from .model import decode
from .tools import ToolError


FAMILY_THRESHOLD = 3
HISTORY_MESSAGES = 128


def normalized_arguments(raw):
    try:
        return json.dumps(decode(raw), sort_keys=True, ensure_ascii=False)
    except (ValueError, RecursionError):
        return raw


def dependency_scope(store, tool, allowed):
    if tool is None or not tool.failure_dependencies:
        return None
    if set(tool.failure_dependencies) - set(allowed):
        return None
    return {key: {"revision": row[0], "stale": row[2]}
            for key, row in store.describe(tool.failure_dependencies).items()}


def input_scope(tool):
    if tool is None:
        return None
    return {"tool_schema": sha256(json.dumps(tool.parameters, sort_keys=True).encode()).hexdigest()}


def prior_receipts(state, call):
    messages = state["messages"]
    start = max(state.get("task_start", 0), len(messages) - HISTORY_MESSAGES)
    name = call["function"]["name"]
    for index in range(len(messages) - 2, start, -1):
        receipt = messages[index]
        if receipt["role"] == "user" and receipt["content"] != PROTOCOL_REMINDER:
            break
        if receipt["role"] != "tool":
            continue
        calls = messages[index - 1].get("tool_calls", [])
        if len(calls) != 1 or calls[0]["id"] != receipt.get("tool_call_id"):
            continue
        function = calls[0]["function"]
        if function["name"] == name:
            yield function["arguments"], decode(receipt["content"])


def matching_rejection(history, arguments, scope, schema):
    if not history:
        return None
    normalized = normalized_arguments(arguments)
    for raw, receipt in history:
        if receipt["ok"]:
            break
        error = receipt["error"]
        previous_scope = error.get("scope")
        if previous_scope is None or previous_scope not in (schema, scope):
            continue
        if error.get("retry_unchanged") is False and normalized_arguments(raw) == normalized:
            return error | {"code": "repeated_tool_error",
                            "original_code": error.get("original_code", error["code"]),
                            "original_call_id": error.get("original_call_id", receipt["call_id"])}
    return None


def failure_feedback(history, call, agent, error):
    if "scope" not in error:
        return None
    original = error.get("original_code", error["code"])
    condition = error.get("precondition") or original
    family, exact = [], []
    arguments = normalized_arguments(call["function"]["arguments"])
    for raw, receipt in history:
        if receipt["ok"]:
            break
        prior = receipt["error"]
        prior_code = prior.get("original_code", prior["code"])
        if (prior.get("scope") != error["scope"] or prior_code != original
                or (prior.get("precondition") or prior_code) != condition):
            continue
        family.append(receipt["call_id"])
        if normalized_arguments(raw) == arguments:
            exact.append(receipt["call_id"])
    if len(family) + 1 == FAMILY_THRESHOLD:
        kind, references = "repeated_precondition_failure", family
    elif len(exact) == 1:
        kind, references = "repeated_arguments", exact
    else:
        return None
    return {"kind": kind, "agent": agent, "tool": call["function"]["name"],
            "error_code": original, "precondition": condition, "scope": error["scope"],
            "occurrences": len(references) + 1,
            "evidence_call_ids": [*reversed(references), call["id"]],
            "advice": "Use the original diagnosis and current evidence to decide whether to change the inputs or strategy."}


def reject_duplicate_assignment(store, history, arguments, allowed):
    if not history:
        return
    try:
        args = decode(arguments)
    except (ValueError, RecursionError):
        return
    if not isinstance(args, dict) or "resume_from" in args:
        return
    normalized = normalized_arguments(arguments)
    for raw, receipt in history:
        if normalized_arguments(raw) != normalized or not receipt["ok"]:
            continue
        data = receipt["data"]
        if data["status"] != "completed" or not data["artifacts"]:
            return
        current, changed = current_references(store, data["artifacts"], allowed)
        if not changed and len(current) == len(data["artifacts"]):
            raise ToolError("duplicate_assignment", f"Use the current artifact references from assignment "
                            f"{data['task_id']}. Provide the new objective if more work is needed.",
                            retry_unchanged=False)
        return
