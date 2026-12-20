"""Only project the model request. Full dialogue, evidence and completion checks stay in LangGraph."""

from core.context import page_reference
from core.model import decode, encode

CONTRACT = "\n\nCurrent task completion standard: "
SECTIONS = ("\n## 联合试排", "\n## 详细策划与逐室任务书")
# Unrelated alternative publishers have incompatible source schemas in these explicit scopes.
OTHER_TOOLS = {
    "program": {"create_brief_draft", "read_brief_draft", "update_brief_draft", "publish_design_brief",
                "report_requirements_analysis"},
    "organize": {"publish_spatial_topology", "publish_access_network", "adopt_layout_option"},
    "compose": {"generate_layout", "revise_layout", "publish_floor_layout", "inspect_layout",
                "study_measured_layout", "explore_layout_options", "realize_layout_option"},
    "floor_review": {"check_area", "publish_area_review"},
    "ground_delivery": set(),
    "read_state": set(),
}


def ground_scope(contract):
    scope = contract.get("scope") or {}
    task = contract.get("task_type")
    if task in ("ground_delivery", "floor_review"):
        return task
    if task == "read_state" and set(scope.get("keys", ())) & {"floor_layout", "floor_review_report"}:
        return task
    if task == "review" and "floor_revision" in scope:
        return "floor_review"
    operation = scope.get("operation")
    if (task, operation) in (("layout", "compose"), ("topology", "organize"), ("requirements", "program")):
        return operation
    return None


def previous_read(message, current):
    if message.get("role") != "tool":
        return message
    row = decode(message["content"])
    if not row.get("ok"):
        return message
    data = row.get("data", {})
    if row.get("tool") == "search_professional_knowledge" and data.get("results"):
        keys = ("record_id", "title", "kind", "pages", "source", "reliability", "conditions")
        refs = [{k: r[k] for k in keys if k in r} for r in data["results"]]
        projected = data | {"results": refs, "reference_only": True}
        return message | {"content": encode(row | {"data": projected})}
    if row.get("tool") == "read_knowledge_evidence" and data.get("evidence_references"):
        # Keep the source excerpt intact. A prior image or generated observation is a locator only.
        projected = {k: v for k, v in data.items() if k not in ("locations", "visual_observations")}
        projected.update(visual_reference_only=True)
        return message | {"content": encode(row | {"data": projected})}
    if row.get("tool") != "read_artifact":
        return message
    ref = data.get("artifact")
    if not ref or ref["key"] not in current:
        return message
    state = current[ref["key"]]
    old = data.get("historical") or state["revision"] != ref["revision"] or state.get("stale")
    if not old and len(message["content"].encode()) < 1600:
        return message
    reference = page_reference(data)
    reference.update(historical=bool(old), reference_only=True)
    return message | {"content": encode(row | {"data": reference})}


def historical_result(row):
    name, data = row["tool"], row.get("data")
    if not row["ok"] or not isinstance(data, dict):
        return row
    if name == "read_state":
        if len(encode(data).encode()) <= 700:
            return row
        brief = {key: {k: v for k, v in item.items() if k != "value"} for key, item in data.items()}
    elif name == "find_floor_issues":
        brief = data | {"items": [{k: r[k] for k in ("id", "index", "code", "owner", "severity", "routeIds")
                                   if k in r} for r in data["items"]]}
    elif name == "measure_floor_layout":
        brief = {k: v for k, v in data.items() if k in (
            "revision", "sources", "eligible", "plan_metrics", "study_revision", "restored_from",
            "geometry_sha256", "assessment_sha256", "service_sha256", "collisions", "outside_m2", "reachable")}
    elif name in ("delegate", "finish"):
        brief = {k: v for k, v in data.items() if k in (
            "agent", "task_id", "status", "stop_reason", "artifacts", "changed_artifacts",
            "resumable", "revisions", "pause_detail", "facts", "recommendation")}
        if "handoff_details" in data:
            brief["facts"] = data["handoff_details"]["facts"]
            brief["recommendation"] = data["handoff_details"]["recommendation"]
        if data.get("feedback"):
            brief["feedback"] = [{k: v for k, v in issue.items() if k in (
                "issue_id", "status", "code", "suggested_agent", "artifact_refs", "affected_entities")}
                for issue in data["feedback"]]
        if data.get("status") != "completed":
            brief["reason"] = (data.get("unverified_comment") or data.get("result") or data.get("message") or "")[:320]
            if data.get("unverified_comment"):
                brief["unverified_comment"] = brief.pop("reason")
    elif name == "compare_floor_versions":
        brief = {k: v for k, v in data.items() if k in ("before", "after", "status", "reasons", "counts", "review")}
    else:
        return row
    return row | {"data": brief, "reference_only": True}


def project_history(group):
    """Summarize processed exchanges only. Keep IDs, original query arguments and all errors."""
    if not group[0].get("tool_calls"):
        return group
    result = [group[0] | {"content": ""}]
    for item in group[1:]:
        row = decode(previous_read(item, {})["content"])
        projected = historical_result(row)
        result.append(item | {"content": encode(projected)} if projected != decode(item["content"]) else item)
    return result


def decision_snapshot(current, purpose):
    if purpose not in ("compose", "ground_delivery", "floor_review"):
        return current
    work = dict(current)
    report = work.get("floor_review_report")
    if report and report.get("first_issue_by_code"):
        examples = {}
        for code, issue in report["first_issue_by_code"].items():
            # Large findings link many rooms/routes. Their stable index remains directly addressable.
            examples[code] = {k: issue[k] for k in ("index", "id", "owner", "severity")}
            if code in ("staff_wait", "clean_soiled_contact"):
                examples[code].update(rooms=issue["rooms"], routeIds=issue["routeIds"])
        report = report | {"first_issue_by_code": examples}
        report["shared_m"] = [{k: v for k, v in item.items() if k != "scope"}
                              for item in report["shared_m"]]
        work["floor_review_report"] = report
    floor = work.get("floor_layout", {})
    if floor.get("revision") and not floor.get("stale"):
        study = work.get("ground_study", {})
        if study and floor.get("study_revision") == study.get("revision"):
            work["ground_study"] = {k: v for k, v in study.items() if k != "alternatives"}
        if purpose == "floor_review":
            work["floor_layout"] = {k: v for k, v in floor.items()
                                    if k not in ("decision", "kinds", "room_scope", "opening_kinds")}
            # Review uses the selected geometry and service mission, not proposal weights.
            for key in ("ground_organization", "design_brief"):
                if key in work:
                    work[key] = {k: v for k, v in work[key].items()
                                 if k not in ("weights", "proposal", "entrances")}
        if purpose == "compose" and floor.get("sources"):
            org = work.get("ground_organization", {})
            if org.get("revision") == floor["sources"].get("ground_organization"):
                work["ground_organization"] = {k: v for k, v in org.items() if k not in ("parts", "links")}
    return work


def comparison_pages(messages, current):
    """Retain a small working set of distinct original pages for side-by-side decisions."""
    keys, keep = set(), set()
    remaining = 12_288
    for index in range(len(messages)-1, 0, -1):
        message = messages[index]
        if message["role"] != "tool":
            continue
        row = decode(message["content"])
        if row.get("tool") != "read_artifact" or not row.get("ok"):
            continue
        data = row.get("data", {})
        ref = data.get("artifact")
        if not ref or data.get("historical"):
            continue
        state = current.get(ref["key"], {})
        if state.get("revision") != ref["revision"] or state.get("stale"):
            continue
        key = (ref["key"], tuple(data.get("path", [])), data.get("offset"), tuple(data.get("item_ids", [])))
        n = len(message["content"].encode())
        if key not in keys and n <= remaining:
            keep.add(index)
            keys.add(key)
            remaining -= n
            if len(keys) == 3:
                break
    return keep


def project_request(messages, tools):
    if not messages or messages[0]["role"] != "system":
        return messages, tools
    prompt, sep, payload = messages[0]["content"].partition(CONTRACT)
    if not sep:
        return messages, tools
    contract = decode(payload)
    purpose = ground_scope(contract)
    if not purpose:
        return messages, tools
    for marker in SECTIONS:
        prompt = prompt.partition(marker)[0]
    if purpose == "read_state":
        prompt += ("\n\n本轮仅查询指定正式成果。历史回答和上一轮的读取回执不满足本轮校验。"
                   "请先按 scope.keys 核实当前版本，再引用相符的本轮数据。")
    # Keep all user goals, confirmations, active handoffs, failures and the last tool batch.
    # Earlier large pages are references to the exact path, not new observations.
    current = decision_snapshot(contract.get("project_work", {}), purpose)
    if current:
        contract["project_work"] = current
        payload = encode(contract)
    incompatible = {r["task_id"] for r in current.get("continuations", [])
                    if r.get("can_resume_report") is False}
    if incompatible:
        contract["resumable_assignments"] = [r for r in contract.get("resumable_assignments", [])
                                             if r["task_id"] not in incompatible]
        payload = encode(contract)
    last = max((i for i, m in enumerate(messages) if m["role"] == "assistant" and m.get("tool_calls")),
               default=len(messages)-1)
    # Place the snapshot beside an actual result without duplicating it in the prefix.
    # Keep the tool data intact, including failures. No assistant message becomes a system instruction.
    updated = None
    recent = {}
    if messages[-1]["role"] == "tool" and messages[-1].get("tool_call_id"):
        recent = decode(messages[-1]["content"])
        if (current and purpose in ("compose", "ground_delivery", "floor_review") and recent.get("tool")
                and recent["tool"] not in ("read_artifact", "read_knowledge_evidence")):
            updated = messages[-1] | {"content": encode(recent | {"project_work": current})}
            payload = encode({k: v for k, v in contract.items() if k != "project_work"})
    result = [messages[0] | {"content": prompt.rstrip()+sep+payload}]
    keep = comparison_pages(messages, current)
    result.extend(previous_read(m, current) if i < last and i not in keep else m
                  for i, m in enumerate(messages[1:], 1))
    if updated is not None:
        result[-1] = updated
    raw = (purpose == "read_state" or recent.get("tool") == "read_artifact"
           or (recent.get("tool") == "read_state" and recent.get("ok") and len(recent.get("data", {})) == 1)
           or not any(t["function"]["name"] == "read_state" for t in tools))
    offered = []
    for t in tools:
        fn = t["function"]
        name = fn["name"]
        if name in OTHER_TOOLS[purpose] or (name == "read_artifact" and not raw):
            continue
        if name == "delegate" and "parameters" in fn:
            params = fn["parameters"]
            props = dict(params["properties"])
            eligible = [r["task_id"] for r in contract.get("resumable_assignments", [])]
            if eligible:
                props["resume_from"] = {"enum": eligible}
                params = params | {"properties": props}
            else:
                props.pop("resume_from", None)
                params = {k: v for k, v in params.items() if k != "anyOf"}
                params.update(properties=props, required=["agent", "assignment", "task_scope"])
            fn = fn | {"parameters": params}
        if name == "delegate" and purpose == "ground_delivery":
            fn = fn | {"description": fn.get("description", "") +
                       " Use compose with current organization_revision for Layout18 including edits. "
                       "explore only produces advisory joint options."}
        if name == "delegate_parallel" and purpose in ("ground_delivery", "floor_review"):
            fn = fn | {"description": fn.get("description", "") +
                       " Read-only area checks only. Delegate a floor report individually."}
        if name == "read_state" and purpose == "read_state":
            fn = fn | {"description": "Read scope.keys in this turn to verify current revisions and obtain metrics."}
        elif name == "read_state":
            fn = fn | {"description": "Read current versions. project_work already covers design decisions. "
                       "For raw evidence request exactly one key to expose read_artifact and its pages."}
        offered.append(t | {"function": fn})
    return result, offered


class DecisionModel:
    def __init__(self, model):
        self.model = model

    def __getattr__(self, name):
        return getattr(self.model, name)

    @staticmethod
    def history_budget(state, maximum):
        # A read already carries a complete fresh page. Leave more room for active synthesis and research.
        scope = state.get("completion_scope", {})
        if scope.get("operation") == "compose" or "floor_revision" in scope:
            return min(maximum, 2_000)
        if state.get("completion_type") in ("ground_delivery", "floor_review"):
            return min(maximum, 3_200)
        return maximum

    def complete(self, messages, tools, publish):
        messages, tools = project_request(messages, tools)
        return self.complete_prepared(messages, tools, publish)

    def complete_prepared(self, messages, tools, publish):
        return self.model.complete(messages, tools, publish)

    project_request = staticmethod(project_request)
    project_history = staticmethod(project_history)
