"""Project-specific handoff evidence. Routing remains a model decision."""
import re

from infrastructure.data import Denied, decode, encode
from .state import record


def reviewer(item, role):
    return (role in {item["source"], "lead"} and role != item["target"]
            and role not in item.get("respondents", []))


def stale_product(state, item):
    for product, revision in item["answer_versions"].items():
        if product in {"brief", "topology", "candidate", "decisions"} and (
                not state.get(product) or state["versions"].get(product) != revision):
            return product
    return None


def _plain(text):
    return re.sub(r"[\W_]", "", text).casefold()


def link_changes(before, after):
    """Compare submitted connections, independently of the author's description."""
    def pairs(topology):
        kinds = {}
        for link in topology["links"]:
            key = tuple(sorted((link["a"], link["b"])))
            kinds.setdefault(key, set()).add(link["kind"])
        return kinds

    old, new = pairs(before), pairs(after)
    changes = {"新增": [], "撤销": [], "类型变化": []}
    for pair in sorted(old.keys() | new.keys()):
        a, b = old.get(pair, set()), new.get(pair, set())
        if len(a - b) == len(b - a) == 1:
            changes["类型变化"].append([*pair, *(a - b), *(b - a)])
        else:
            changes["新增"].extend([*pair, kind] for kind in sorted(b - a))
            changes["撤销"].extend([*pair, kind] for kind in sorted(a - b))
    return {key: rows for key, rows in changes.items() if rows}


def update_issues(state, decision, action):
    role = state["role"]
    pending = {q["id"]: q for q in state["issues"]}
    waiting = {q["id"]: q for q in state.get("awaiting", [])}
    target = getattr(decision, "target", None)
    issue = getattr(decision, "issue", "")
    answers = {}
    referrals = getattr(decision, "refer", [])
    rulings = getattr(decision, "rulings", {})
    returns = getattr(decision, "reopen", [])
    changes = [*referrals, *returns, *decision.resolved, *decision.checks]
    if len(set(changes)) != len(changes):
        raise ValueError("不能同时对同一编号作重复或相斥的变更。退回只填 reopen，依据写入 reason，checks 中连空值也要省略。")
    for key, ruling in rulings.items():
        if role != "lead" or key not in pending or len(ruling.strip()) < 8:
            raise ValueError(f"仅 Lead 可对待答 {key} 给出有依据的裁决。")
        pending[key] = dict(pending[key], ruling=ruling, ruled=state["turn"])
    for key in referrals:
        item = pending.get(key)
        if not item or role not in ("lead", item["target"]):
            raise ValueError(f"{key} 只可由责任人或 Lead 改派待答问题。")
        if target == item["target"] or target == item["source"]:
            raise ValueError(f"{key} 请改派给其他责任人，不能转回提问人。原责任人继续处理时无需 refer。")
        pending[key] = dict(item, owner=target, target=target, referred=state["turn"],
                            referral=decision.reason)
    for key, evidence in decision.checks.items():
        if key not in waiting or not reviewer(waiting[key], role):
            raise ValueError(f"{key} 仅可由提问方或未参与答复的 Lead 复核。")
        if len(_plain(evidence)) < 6 or _plain(evidence) == _plain(waiting[key]["response"]):
            raise ValueError(f"请提供 {key} 的复核证据，写明核对对象、方法与结果。")
        if product := stale_product(state, waiting[key]):
            raise ValueError(f"{key} 答复依据 {product} 已失效或换版，只用 reopen 退回重核，省略该编号的 checks。")
        del waiting[key]
    for key in returns:
        if key not in waiting or not reviewer(waiting[key], role) or waiting[key]["target"] != target:
            raise ValueError(f"{key} 复核未通过时请原编号退回责任人。")
        item = waiting.pop(key)
        pending[key] = {k: v for k, v in item.items() if k not in {"response", "answered", "answer_versions"}}
        pending[key]["returned"] = decision.reason
        pending[key]["respondents"] = sorted({*item.get("respondents", []), item["target"]})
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
                    checks=decision.checks, reopen=returns, refer=referrals, rulings=rulings,
                    versions=state["versions"])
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
    directions = args.get("placements")
    if directions is None:
        directions = []
    elif not isinstance(directions, list):
        directions = "接面参数格式错误"
    return dict(attribution=category, previous=directions)


def _trial_note(note):
    if len(note) <= 1200:
        return note
    prefix, marker, tail = note.partition("{")
    if marker:
        try:
            detail = decode(marker + tail)
        except Denied:
            detail = None
        if isinstance(detail, dict):
            data = {k: detail[k] for k in ("attempts", "deepest_placed", "rejected", "failed_entries",
                                           "empty_by_room", "last_conflict", "code") if k in detail}
            while data and len(encode(data)) > 900:
                data.pop(max(data, key=lambda k: len(encode(data[k]))))
            return prefix[:180] + "（摘要）" + encode(data).decode()
    return prefix[:600] + "（原回执过长，已节选）"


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
            for name, label in (("refer", "改派"), ("rulings", "裁决"), ("reopen", "退回")):
                if e.get(name):
                    transfers[-1][label] = e[name]
        if action == "solve" and not e.get("published") and len(attempts) < 4:
            versions = {k: e.get("versions", {}).get(k) for k in ("brief", "topology")}
            current = all(state.get(k) and v and v == state["versions"].get(k) for k, v in versions.items())
            attempts.append(dict(item, 版本=versions, 现行=current, 结果=_trial_note(e["note"]),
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
    if state.get("topology"):
        last = next((e for e in reversed(events) if e.get("link_changes")
                     and e["versions"].get("topology") == state["versions"].get("topology")), None)
        if last:
            visible["本版接面变化"] = {k: v[:12] for k, v in last["link_changes"].items()}
    if state.get("awaiting"):
        visible["待复核"] = state["awaiting"]
    return visible
