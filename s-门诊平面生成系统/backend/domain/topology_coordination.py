"""Task and evidence shared by the coordinator, requirements agent and topology agent."""

from domain.floor_draft import fingerprint, release_hash
from domain.inputs import DesignError


TOPOLOGY_ACTIONS = {"start_topology", "revise_topology", "confirm_topology"}
ROOM_FIELDS = ("name", "type", "group", "department", "count", "capacity", "min_area_m2", "max_area_m2", "target_net_m2", "modes")


def topology_assignment(action, message, assignment, decision=None):
    """The user owns the instruction. A router may quote a smaller span of it."""
    text = (message or "").strip()
    original = (decision or {}).get("request") or ""
    focus = (assignment or {}).get("focus", "")
    if focus and focus not in text and focus not in original:
        focus = ""
    if not focus and action == "revise_topology":
        focus = text
    return dict(sender="coordinator", recipient="topology", action=action, request=text,
                original_request=original, focus=focus)


def received_task(request):
    task = request.get("topology_task")
    if task is None:
        return {}
    if (not isinstance(task, dict) or task.get("sender") != "coordinator" or task.get("recipient") != "topology"
            or task.get("action") not in TOPOLOGY_ACTIONS
            or any(not isinstance(task.get(k), str) or len(task[k]) > 2000
                   for k in ("request", "original_request", "focus"))):
        raise DesignError("拓扑委派缺少有效的动作、原始请求或修改范围。")
    if task["focus"] and all(task["focus"] not in task[k] for k in ("request", "original_request")):
        raise DesignError("拓扑委派的修改范围须来自用户原话。")
    return task


def model_summary(graph):
    model = graph.get("model", {}).get("access_gcn") or {}
    rows = graph.get("candidates", [])
    choices = [dict(pair=e["pair"], **e["model_evidence"]) for e in graph.get("edges", []) if e.get("model_evidence")]
    return dict(status=graph.get("model_status", "not_reported"), checkpoint_sha256=model.get("sha256"),
                mapped_rooms=len(model["types_by_id"]) if "types_by_id" in model else None,
                unmapped_rooms=len(model["unmapped_ids"]) if "unmapped_ids" in model else None,
                scored_pairs=len(rows), nominated_pairs=sum(bool(r.get("nominated")) for r in rows),
                selected_count=len(choices), selected=choices[:12])


def exploratory_evidence(state):
    graph, floor = state.get("topology") or {}, state.get("floor")
    if (not floor or not graph.get("floor_draft_revision") or graph["floor_draft_revision"] != release_hash(floor)
            or graph.get("checksum") != fingerprint({k: v for k, v in graph.items() if k != "checksum"})):
        return {}
    return dict(revision=graph["revision"], selected=graph.get("selected"), status=graph.get("status"),
                access_gcn=model_summary(graph), questions=graph.get("questions", []), zoning=graph.get("zoning", []))


def room_changes(before, after):
    def instances(brief):
        return {r["id"]: r for r in brief.get("rooms", [])}
    old, new = instances(before), instances(after)
    changes = []
    for rid in sorted(old.keys() | new.keys()):
        a, b = old.get(rid, {}), new.get(rid, {})
        fields = [k for k in ROOM_FIELDS if a.get(k) != b.get(k)]
        if fields:
            changes.append(dict(id=rid, schedule_id=(a or b).get("space_id") or rid,
                                operation="add" if not a else "remove" if not b else "update",
                                before={k: a[k] for k in fields if k in a}, after={k: b[k] for k in fields if k in b}))
    return changes


def requirements_feedback(state):
    graph = state.get("topology") or {}
    amendments = graph.get("amendments")
    review = graph.get("requirements_review")
    draft = state.get("floor")
    if review and draft and graph.get("floor_draft_revision") == release_hash(draft) and graph.get("checksum") == fingerprint(
            {k: v for k, v in graph.items() if k != "checksum"}):
        return dict(sender="topology", recipient="requirements", status="awaiting_requirements_review",
                    topology_revision=graph.get("revision"), review=review, changes=[])
    if not amendments:
        if not (review and draft and (graph.get("floor_packet") or {}).get("revision") == release_hash(draft)):
            return {}
    packet = graph.get("floor_packet") or {}
    receipt = dict(sender="topology", recipient="requirements", topology_revision=graph.get("revision"),
                   packet_checksum=packet.get("checksum"))
    if (not draft or not packet.get("checksum") or packet.get("revision") != release_hash(draft)
            or packet["checksum"] != fingerprint({k:v for k,v in packet.items() if k != "checksum"})
            or graph.get("checksum") != fingerprint({k:v for k,v in graph.items() if k != "checksum"})):
        return receipt | dict(status="stale", changes=[])
    changes = []
    for item in amendments or []:
        if item.get("packet_checksum") != packet["checksum"]:
            return receipt | dict(status="stale", changes=[])
        field = item["field"]
        old = graph["input"].get(field, {})
        proposed = item.get("proposed") or {}
        if field == "brief":
            changes.extend(room_changes(old, proposed))
            changes.extend(dict(field="brief", attribute=k, before=old.get(k), after=proposed.get(k))
                           for k in sorted((old.keys() | proposed.keys()) - {"rooms", "source"})
                           if old.get(k) != proposed.get(k))
        if field == "site":
            # Geometry belongs to the site/requirements workflow. Never send point arrays to a text editor.
            changes.append(dict(field="site", changed_fields=sorted(k for k in old.keys() | proposed.keys()
                                                                    if old.get(k) != proposed.get(k))))
    return receipt | dict(status="awaiting_requirements_review", changes=changes, review=review)
