"""Permission-checked project references and notes for specialist handoffs."""

from .artifacts import handoff_artifacts
from .context import artifact_refs
from .tools import ToolError


RESUMABLE = frozenset(("blocked", "failed", "limit_reached", "needs_input"))


def preceding_assignment(state, args):
    if "resume_from" not in args:
        return None
    previous = state.get("continuations", {}).get(args["resume_from"])
    if not previous or previous["agent"] != args["agent"] or previous["status"] not in RESUMABLE:
        raise ToolError("invalid_continuation", "Choose an unfinished assignment for this role in the active task")
    return previous


def pending_assignments(state, allowed_roles):
    recent = reversed(list(state.get("continuations", {}).items()))
    return [{"task_id": task_id, "agent": row["agent"], "status": row["status"]}
            for task_id, row in recent if row["status"] in RESUMABLE and row["agent"] in allowed_roles][:6]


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


def completed_assignment(child, scope, evidence, allowed):
    publications = {item["artifact"]["key"]: item for item in evidence if "artifact" in item}
    active = handoff_artifacts(evidence, child["agent"], allowed)
    return {"agent": child["agent"], "scope": scope, "status": child["status"],
            "notes": child.get("working_context", {}), "references": project_references(child, allowed) + active,
            "publications": list(publications.values()), "read_only": child.get("delegation_read_only", False)}
