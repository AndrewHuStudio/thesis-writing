"""A bounded, document-local work record. Only actual receipts establish design facts."""

from domain.floor_draft import fingerprint, release_hash
from domain.inputs import DesignError
from domain.project_facts import declared_changes, fact_record
from orchestration.task_delivery import DELIVERABLES, initial_deliverable
from orchestration.planning_scope import advice_only_reply, affirmative_design, prior_goal, profile_answer


CAPABILITIES = {"整层": ["分析需求", "探索与修改拓扑", "在受支持的共用走廊图谱上生成并审查概念平面", "核验后正式交接"],
                "单区": ["确认拓扑", "生成几何", "审查所选方案"]}


def versions(state):
    result = {}
    for key in ("floor", "program", "topology", "report"):
        value = state.get(key)
        if value:
            result[key] = value.get("checksum") or fingerprint(value)
    return result


def start_record(state):
    prior = state.get("task_state") or {}
    if not isinstance(prior, dict):
        raise DesignError("跨轮任务状态应为对象。")
    for key in ("completed", "decisions", "expired"):
        items = prior.get(key, [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise DesignError("已保存的任务回执格式无效。")
    if (not isinstance(prior.get("goal", ""), str) or not isinstance(prior.get("remaining", []), list)
            or any(not isinstance(item, str) for item in prior.get("remaining", []))
            or not isinstance(prior.get("artifacts", {}), dict) or not isinstance(prior.get("focus", {}), dict)
            or type(prior.get("handoffs", 0)) is not int):
        raise DesignError("已保存的目标或成果版本格式无效。")
    latest = state.get("message") or ""
    inputs = prior.get("user_inputs", [])
    if not isinstance(inputs, list) or any(not isinstance(text, str) or len(text) > 2000 for text in inputs):
        raise DesignError("已保存的项目补充条件格式无效。")
    inputs = inputs[-16:]
    if latest and not state.get("design_result") and not state.get("selection_only") and latest not in inputs:
        inputs = [*inputs[-15:], latest]
    goal = prior_goal(state) if profile_answer(state) or state.get("answered_decision") else prior.get("goal")
    if affirmative_design(latest) and not (state.get("design_result") or state.get("answered_decision")):
        goal = latest
    changes = {} if state.get("design_result") or advice_only_reply(state) else declared_changes(latest)
    facts = fact_record(prior.get("project_facts"), changes, latest)
    return dict(schema="design_task.v1", project_facts=facts, generation_basis=prior.get("generation_basis"), deliverable=initial_deliverable(state, prior), goal=(goal or latest)[:2000], latest=latest,
                user_inputs=inputs, scope="consult" if advice_only_reply(state) else "design" if affirmative_design(latest) else prior.get("scope", "design"),
                handoffs=prior.get("handoffs", 0) if state.get("design_result") else 0,
                remaining=list(prior.get("remaining") or [])[:12],
                decisions=list(prior.get("decisions") or [])[-12:],
                focus=dict(prior.get("focus") or {}),
                completed=list(prior.get("completed") or [])[-20:], expired=list(prior.get("expired") or [])[-12:],
                artifacts=dict(prior.get("artifacts") or {}), capabilities=CAPABILITIES)


def update_plan(record, plan):
    if not isinstance(plan, dict) or set(plan) - {"goal", "scope", "remaining", "deliverable", "facts"}:
        raise DesignError("任务范围格式错误。")
    goal = plan.get("goal")
    scope = plan.get("scope")
    remaining = plan.get("remaining")
    if not isinstance(goal, str) or not 0 < len(goal) <= 400 or scope not in {"consult", "design", "explore"}:
        raise DesignError("任务目标或范围无效。")
    if not isinstance(remaining, list) or len(remaining) > 12 or any(
            not isinstance(item, str) or not 0 < len(item) <= 180 for item in remaining):
        raise DesignError("未完成事项格式错误。")
    if "facts" in plan:
        if not isinstance(plan["facts"], dict):
            raise DesignError("项目更正须提供字段与原文。")
        record["facts"] = plan["facts"]
    if "deliverable" in plan:
        if not isinstance(plan["deliverable"], str) or plan["deliverable"] not in DELIVERABLES:
            raise DesignError("无法识别委托的成果类型。")
        record["deliverable"] = plan["deliverable"]
    record.update(goal=goal, scope=scope, remaining=remaining)


def exclude_stale_inputs(record, state):
    graph = state.get("topology") or {}
    floor = state.get("floor")
    basis = graph.get("floor_draft_revision") or (graph.get("floor_packet") or {}).get("revision")
    report = state.get("report") or {}
    generated_from = ((report.get("topology") or {}).get("selected_design") or {}).get("checksum")
    stale = []
    if floor and basis and basis != release_hash(floor):
        stale.append("topology")
        state.pop("confirmed_topology", None)
        state["has_topology"] = False
    if report and ("topology" in stale or generated_from and generated_from != graph.get("checksum")):
        stale.append("report")
        state.pop("selected_scheme", None)
    for key in stale:
        item = state.pop(key)
        expired = dict(artifact=key, version=item.get("checksum") or fingerprint(item))
        if expired not in record["expired"]:
            record["expired"].append(expired)


def refresh_record(record, state, *, blocked=None):
    valid = versions(state)
    for key, old in record["artifacts"].items():
        if valid.get(key) != old:
            item = {"artifact": key, "version": old}
            if item not in record["expired"]:
                record["expired"].append(item)
    floor = state.get("floor") or {}
    topology = state.get("topology") or {}
    if record["focus"].get("floor_version") != valid.get("floor"):
        record["focus"] = {}
    record.update(artifacts=valid, expired=record["expired"][-12:],
                  confirmed=dict(floor.get("approvals") or {}, program=state.get("program_confirmed") is True,
                                 topology=state.get("confirmed_topology"), selected=topology.get("selected"),
                                 scheme=(state.get("selected_scheme") or {}).get("id")),
                  materials=[k for k in ("brief", "analysis", "research", "case_report") if state.get(k)],
                  blockers=[blocked] if blocked else list(floor.get("blockers") or []),
                  requires_confirmation=["正式交接首层配置", "确认单区版本并生成", "替换活动项目"])
    record["autonomous"] = (["测量", "查阅", "调研"] if record["scope"] == "consult" else
                            ["测量", "查阅", "调研", "在当前任务范围内编辑或探索"])
    return record


def completed(record, action, status, version=None):
    item = dict(action=action, status=status, version=version)
    if item not in record["completed"]:
        record["completed"] = [*record["completed"][-19:], item]

def specialist_context(record):
    return {key: record[key] for key in ("goal", "scope", "deliverable", "remaining", "decisions", "focus", "user_inputs", "project_facts") if record.get(key)}


def remember_focus(record, facts, assignment):
    space = facts.get("updated_space")
    if not space and assignment.get("section") == "spaces" and len(facts.get("spaces") or []) == 1:
        space = facts["spaces"][0]
    if not space and facts.get("status") == "unchanged" and facts.get("space_id"):
        space = {"id": facts["space_id"]}
    if not space:
        changed = {c.get("id") for c in facts.get("changes", []) if c.get("category") == "空间" and c.get("operation") != "删除"}
        if len(changed) == 1:
            space = {"id": changed.pop()}
    if space and space.get("id") and "floor" in record["artifacts"]:
        record["focus"] = dict(space_id=space["id"], floor_version=record["artifacts"]["floor"])
