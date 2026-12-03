"""A bounded, document-local work record. Only actual receipts establish design facts."""

from domain.floor_draft import fingerprint
from domain.inputs import DesignError
from orchestration.planning_scope import advice_only_reply, affirmative_design, prior_goal, profile_answer


CAPABILITIES = {"整层": ["分析需求", "探索与修改拓扑", "核验后正式交接"],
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
    latest = state.get("message") or ""
    goal = prior_goal(state) if profile_answer(state) or state.get("answered_decision") else prior.get("goal")
    if affirmative_design(latest) and not (state.get("design_result") or state.get("answered_decision")):
        goal = latest
    return dict(schema="design_task.v1", goal=(goal or latest)[:2000], latest=latest,
                scope="consult" if advice_only_reply(state) else "design" if affirmative_design(latest) else prior.get("scope", "design"),
                handoffs=prior.get("handoffs", 0) if state.get("design_result") else 0,
                remaining=list(prior.get("remaining") or [])[:12],
                completed=list(prior.get("completed") or [])[-20:], expired=list(prior.get("expired") or [])[-12:],
                artifacts=dict(prior.get("artifacts") or {}), capabilities=CAPABILITIES)


def update_plan(record, plan):
    if not isinstance(plan, dict) or set(plan) - {"goal", "scope", "remaining"}:
        raise DesignError("任务范围格式错误。")
    goal = plan.get("goal")
    scope = plan.get("scope")
    remaining = plan.get("remaining")
    if not isinstance(goal, str) or not 0 < len(goal) <= 400 or scope not in {"consult", "design", "explore"}:
        raise DesignError("任务目标或范围无效。")
    if not isinstance(remaining, list) or len(remaining) > 12 or any(
            not isinstance(item, str) or not 0 < len(item) <= 180 for item in remaining):
        raise DesignError("未完成事项格式错误。")
    record.update(goal=goal, scope=scope, remaining=remaining)


def refresh_record(record, state, *, blocked=None):
    valid = versions(state)
    for key, old in record["artifacts"].items():
        if valid.get(key) != old:
            item = {"artifact": key, "version": old}
            if item not in record["expired"]:
                record["expired"].append(item)
    floor = state.get("floor") or {}
    topology = state.get("topology") or {}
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
