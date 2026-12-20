"""Identify recurring rejection evidence without making a strategy decision."""

import json
from hashlib import sha256

from .context import PROTOCOL_REMINDER, page_reference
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


def failure_feedback(history, call, agent, error, state=None):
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
    if error["code"] == "repeated_tool_error" and state and state.get("steps", 0) >= 5:
        # Same stable rejection on the immediately preceding attempts. A changed query,
        # another tool, additional input or a resume gets a fresh opportunity.
        repeated = []
        for i in range(len(state["messages"]) - 2, 0, -2):
            prior = state["messages"][i]
            calls = state["messages"][i - 1].get("tool_calls", ())
            if prior["role"] != "tool" or len(calls) != 1:
                break
            receipt = decode(prior["content"])
            if (receipt["ok"] or receipt["tool"] != call["function"]["name"] or receipt["call_id"] not in exact
                    or receipt["error"].get("scope") != error["scope"]
                    or normalized_arguments(calls[0]["function"]["arguments"]) != arguments):
                break
            repeated.append(receipt["call_id"])
            if len(repeated) == 4:
                return dict(kind="repeated_rejection", agent=agent, tool=receipt["tool"], consecutive=4,
                            error_code=original, precondition=condition, occurrences=5,
                            evidence_call_ids=[*reversed(repeated), call["id"]],
                            advice="Resume with corrected arguments or a different source of evidence.")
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


def page_overlap(page, prior):
    """Compare returned positions, never requested limits. Filtered rows retain original indices."""
    fields = ("artifact", "path", "kind", "historical", "stale", "dependencies")
    peers = [old for old in prior if all(old.get(k) == page.get(k) for k in fields)]
    if not peers:
        return None
    if page in peers:
        return {"kind": "same_page", "new": 0}

    def positions(data):
        if data.get("kind") == "text":
            start = data["offset"]
            return set(range(start, start + len(data["value"])))
        return {(r["index"], bool(r.get("expand"))) for r in data.get("items", [])}

    wanted = positions(page)
    known = set().union(*(positions(old) for old in peers))
    if not wanted.intersection(known):
        return None
    unseen = len(wanted - known)
    return {"kind": "partial_overlap" if unseen else "covered", "new": unseen,
            "overlap": len(wanted) - unseen}


def observation_key(name, data):
    raw = json.dumps([name, data], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(raw.encode()).hexdigest()


def visible_observations(messages):
    keys = []
    for message in messages:
        if message["role"] == "tool":
            row = decode(message["content"])
            if row.get("ok") and row.get("observation_scope") and "data" in row:
                keys.append(observation_key(row["tool"], row["data"]))
    return keys


def observation(store, state, call, receipt, allowed, schema):
    """Annotate a fresh permission-checked read. No raw page is served from a stale cache."""
    args = decode(call["function"]["arguments"])
    data = receipt["data"]
    tool = call["function"]["name"]
    # A new request, recovery, access change or dependency boundary starts a new series.
    identity = [str(store.path.resolve()), list(allowed), state["agent"], state["task_id"],
                state.get("turn_id"), state.get("delegation_read_only"), state.get("completion_scope"), schema]
    if tool == "read_artifact" and data.get("historical"):
        keys = [data["artifact"]["key"], *(d["key"] for d in data.get("dependencies", []))]
        identity.append({k: (r, stale) for k, (r, _, stale) in store.describe(keys).items()})
    scope = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    receipt["observation_scope"] = scope
    previous = []
    for item in reversed(state.get("evidence", [])):
        if item.get("artifact"):
            break
        if item.get("task_id") != state["task_id"] or item["agent"] != state["agent"]:
            continue
        old = item["receipt"]
        if item["tool"] == tool and old.get("observation_scope") == scope and old.get("ok"):
            previous.append(item)
    if not previous:
        return
    if tool == "read_artifact":
        previous = [i for i in previous if all(i["receipt"]["data"].get(k) == data.get(k)
                    for k in ("artifact", "path", "kind", "historical", "stale", "dependencies"))]
        match = page_overlap(data, [i["receipt"]["data"] for i in previous])
        if not match:
            return
        match["page"] = page_reference(data)
        previous = [i for i in previous if page_overlap(data, [i["receipt"]["data"]])]
    else:
        previous = [i for i in previous if i["arguments"] == args and i["receipt"]["data"] == data]
        if not previous:
            return
        match = {"kind": "same_observation", "new": 0}
    last = state["messages"][-2]
    feedback = decode(last["content"]).get("execution_feedback", {}) if last["role"] == "tool" else {}
    visible = set(state.get("active_observations", ()))
    active = [i["receipt"]["data"] for i in previous
              if observation_key(tool, i["receipt"]["data"]) in visible]
    covered = page_overlap(data, active) if tool == "read_artifact" else bool(active)
    restored = not match["new"] and (not covered or (tool == "read_artifact" and covered["new"] > 0))
    match.update(restored=restored, evidence_call_ids=[i["call_id"] for i in previous[:4]],
                 consecutive=0 if restored or match["new"] else feedback.get("consecutive", 0) + 1,
                 repeated=0 if match["new"] else feedback.get("repeated", 0) + 1,
                 advice="Use returned evidence, request an uncovered range or a version comparison, "
                        "or report what is still missing. Re-read if the detail is no longer visible.")
    receipt["execution_feedback"] = match


def progress_pause(receipt):
    feedback = receipt.get("execution_feedback", {})
    # Restoring missing details is useful. A longer cycle of nothing but restores
    # should still surface the unresolved comparison instead of spending the whole task.
    if feedback.get("consecutive", 0) >= 4 or feedback.get("repeated", 0) >= 10:
        return {"status": "limit_reached", "stop_reason": "no_progress", "pause_detail": feedback,
                "result": "Repeated observations supplied no new evidence. Resume to revise the query or objective."}
    return {}
