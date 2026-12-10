"""Permission-checked project references and notes for specialist handoffs."""

from itertools import pairwise

from .artifacts import handoff_artifacts
from .context import artifact_refs
from .model import decode
from .tools import ToolError


RESUMABLE = frozenset(("blocked", "failed", "limit_reached", "needs_input"))


def continued_sources(state, assignments):
    sources = {row["resume_from"] for row in assignments.values() if row.get("resume_from")}
    legacy = {task_id for task_id, row in assignments.items() if "resume_from" not in row}
    if not legacy:
        return sources

    # Earlier checkpoints recorded the link only in the tool call and successful receipt.
    for assistant, tool in pairwise(state.get("messages", [])[state.get("task_start", 0):]):
        calls = assistant.get("tool_calls", [])
        if assistant["role"] != "assistant" or len(calls) != 1 or tool["role"] != "tool":
            continue
        call = calls[0]
        if call["function"]["name"] != "delegate" or tool["tool_call_id"] != call["id"]:
            continue
        receipt = decode(tool["content"])
        if receipt["ok"] and receipt["data"]["task_id"] in legacy:
            source = decode(call["function"]["arguments"]).get("resume_from")
            if source:
                sources.add(source)
    return sources


def preceding_assignment(state, args):
    if "resume_from" not in args:
        return None
    source = args["resume_from"]
    assignments = state.get("continuations", {})
    previous = assignments.get(source)
    if (not previous or previous["agent"] != args["agent"] or previous["status"] not in RESUMABLE
            or source in continued_sources(state, assignments)):
        raise ToolError("invalid_continuation", "Choose an unfinished assignment for this role in the active task",
                        retry_unchanged=False)
    return previous


def pending_assignments(state, allowed_roles):
    assignments = state.get("continuations", {})
    sources = continued_sources(state, assignments)
    return [{"task_id": task_id, "agent": row["agent"], "status": row["status"]}
            for task_id, row in reversed(assignments.items())
            if row["status"] in RESUMABLE and row["agent"] in allowed_roles and task_id not in sources][:6]


def current_references(store, references, allowed):
    """Return authorized current references and version notices for old dependencies."""
    unique = {ref["key"]: ref for ref in references if ref["key"] in allowed}
    versions = store.describe(unique)
    current, changed = [], []
    for key, ref in unique.items():
        latest, _, stale = versions[key]
        if latest == ref["revision"] and not stale:
            current.append(ref)
        else:
            changed.append(ref | {"current_revision": latest, "stale": stale})
    return current, changed


def project_references(state, allowed):
    refs = []
    for row in state.get("evidence", ()):
        if "artifact" in row:
            refs.append(row["artifact"])
        else:
            refs.extend(artifact_refs(row["receipt"] | {"tool": row["tool"]}, allowed))
    return refs


def prepare_handoff(store, state, args, allowed):
    previous = preceding_assignment(state, args)
    inherited = {"source_task_id": state["task_id"]}
    if notes := state.get("working_context"):
        inherited["parent_notes"] = notes
    refs = project_references(state, allowed)
    if previous:
        inherited["resume_from"] = args["resume_from"]
        if previous["notes"]:
            inherited["prior_notes"] = previous["notes"]
        refs.extend(previous["references"])
    current, changed = current_references(store, refs, allowed)
    if current:
        inherited["artifacts"] = current
    if changed:
        inherited["changed_artifacts"] = changed
    replay = []
    if previous:
        valid = {(ref["key"], ref["revision"]) for ref in current}
        replay = [row for row in previous["publications"]
                  if (row["artifact"]["key"], row["artifact"]["revision"]) in valid]
    return inherited, replay


def completed_assignment(child, scope, evidence, allowed, *, resume_from):
    publications = {item["artifact"]["key"]: item for item in evidence if "artifact" in item}
    active = handoff_artifacts(evidence, child["agent"], allowed)
    return {"agent": child["agent"], "scope": scope, "status": child["status"], "resume_from": resume_from,
            "notes": child.get("working_context", {}), "references": project_references(child, allowed) + active,
            "publications": list(publications.values()), "read_only": child.get("delegation_read_only", False)}
