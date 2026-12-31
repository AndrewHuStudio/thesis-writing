"""Project-specific handoff evidence. Routing remains a model decision."""
from infrastructure.data import decode
from .state import record


def reviewer(item, role):
    return role in {item["source"], "lead"} and role != item["target"]


def update_issues(state, decision, action):
    role = state["role"]
    pending = {q["id"]: q for q in state["issues"]}
    waiting = {q["id"]: q for q in state.get("awaiting", [])}
    target = getattr(decision, "target", None)
    issue = getattr(decision, "issue", "")
    answers = {}
    for key, evidence in decision.checks.items():
        if key not in waiting or not reviewer(waiting[key], role):
            raise ValueError(f"{key} 仅可由提问方或未参与答复的 Lead 复核。")
        if len(evidence.strip()) < 6:
            raise ValueError(f"请提供 {key} 的复核证据，写明核对对象、方法与结果。")
        for product, revision in waiting[key]["answer_versions"].items():
            if product in {"brief", "topology", "candidate"} and (
                    not state.get(product) or state["versions"].get(product) != revision):
                raise ValueError(f"{key} 答复依据 {product} 已失效或换版，请用 reopen 退回重核。")
        del waiting[key]
    returns = getattr(decision, "reopen", [])
    for key in returns:
        if key not in waiting or not reviewer(waiting[key], role) or waiting[key]["target"] != target:
            raise ValueError(f"{key} 复核未通过时请原编号退回责任人。")
        item = waiting.pop(key)
        pending[key] = {k: v for k, v in item.items() if k not in {"response", "answered", "answer_versions"}}
    for key in decision.resolved:
        if key not in pending or pending[key]["target"] != role:
            raise ValueError(f"{key} 不是你的待答问题，请按现行编号交由责任专业答复。")
        if len(decision.resolved) > 1 and key not in decision.reason:
            raise ValueError(f"多项答复请在 reason 中逐条注明编号和依据，缺 {key}。")
        item = pending.pop(key)
        answers[key] = decision.reason
        waiting[key] = dict(item, response=decision.reason, answered=state["turn"],
                            answer_versions={k: v for k, v in state["versions"].items() if state.get(k)})
    if issue:
        others = list(pending.values()) + list(waiting.values())
        if any(q["problem"].strip() == issue.strip() for q in others):
            raise ValueError("重复提问。请沿用已有编号，在 reason 中说明新证据。")
        key = f"Q{state['turn']}"
        pending[key] = dict(id=key, source=role, target=target, owner=target,
                            problem=issue, versions=state["versions"])
    if action == "finish" and (pending or waiting):
        raise ValueError(f"仍有待答 {list(pending)} 或待独立复核 {list(waiting)}。请先交接处理。")
    events = record(state, role, action, decision.reason, target=target, issue=issue,
                    owner=target if issue else None, resolved=decision.resolved, answers=answers,
                    checks=decision.checks, reopen=returns, versions=state["versions"])
    return dict(issues=list(pending.values()), awaiting=list(waiting.values()), events=events)


def solve_evidence(note, call):
    if note.startswith("unknown"):
        category = "搜索预算耗尽" if "attempt_limit" in note else "本次未找到解"
    elif note.startswith("infeasible"):
        category = "工具报告约束冲突"
    elif note.startswith("invalid"):
        category = "输入不合要求"
    else:
        category = "需核对工具回执"
    args = decode(call["tool_calls"][0]["function"]["arguments"])
    directions = args.get("placements") or []
    return dict(attribution=category, previous=directions)


def summary(state):
    """Derive bounded summaries from the event log, without copying old artifacts."""
    role, events = state["role"], state["events"]
    progress, memory, attempts, transfers = {}, [], [], []
    for e in reversed(events):
        who, action = e["role"], e["action"]
        if who in ("operator", "user"):
            continue
        item = dict(轮次=e["turn"], 动作=action)
        if who not in progress:
            progress[who] = item
        if action == "transfer" and len(transfers) < 3:
            transfers.append(dict(item, 来源=who, 去向=e["target"], 说明=e["note"][:240],
                                  答复=list(e.get("resolved", [])), 已复核=e.get("checks", {})))
        if action == "solve" and not e.get("published") and len(attempts) < 4:
            versions = {k: e.get("versions", {}).get(k) for k in ("brief", "topology")}
            current = all(state.get(k) and v and v == state["versions"].get(k) for k, v in versions.items())
            attempts.append(dict(item, 版本=versions, 现行=current, 结果=e["note"][:600],
                                 接面=e.get("previous", "未记录"), 判断=e.get("attribution", "见回执")))
        if who == role and len(memory) < 4 and action not in ("solve", "check_program", "prediction_dictionary"):
            memory.append(dict(item, 版本=e.get("versions", {}), 摘要=e["note"][:160]))
    visible = {"团队进展": progress}
    if memory:
        visible["工作记忆"] = memory[::-1]
    if attempts:
        current_turns = sorted({e["turn"] for e in events if e["action"] == "solve"
                                and e["note"].startswith("unknown") and "attempt_limit" in e["note"]
                                and all(state.get(k) and e.get("versions", {}).get(k) == state["versions"].get(k)
                                        for k in ("brief", "topology"))})
        progress["layout"] = dict(progress["layout"], 本版搜索耗尽轮次=current_turns,
                                  计数依据="按本版轮次去重。摘要与历史回执可能重复，交接陈述与此冲突时以此为准。")
        visible["布局反馈"] = attempts[::-1]
    if transfers:
        visible["近期交接"] = transfers[::-1]
    if state.get("awaiting"):
        visible["待复核"] = state["awaiting"]
    return visible
