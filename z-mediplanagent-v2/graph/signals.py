"""Advisory facts derived from the active project. No decisions or state updates."""
from infrastructure.data import Denied, decode
from .coordination import reviewer, stale_product


def _measurements(note):
    """Read only measured fields from a solver receipt, never the surrounding prose."""
    if "{" not in note:
        return {}
    try:
        data = decode(note[note.index("{"):])
    except Denied:
        return {}
    result = {key: data[key] for key in ("deepest_placed", "attempts", "minimum_area", "buildable_area")
              if type(data.get(key)) in (int, float)}
    entries = data.get("failed_entries")
    if isinstance(entries, list):
        failed = [dict(entry=row["entry"], room=row["room"], count=row["count"])
                  for row in entries[:3] if isinstance(row, dict) and type(row.get("count")) is int
                  and all(isinstance(row.get(k), str) for k in ("entry", "room"))]
        if failed:
            result["failed_entries"] = failed
    return result


def _attempts(state):
    """Count distinct failed solve turns since the last submission on this revision."""
    attempts = {}
    for event in state["events"]:
        if event["action"] != "solve":
            continue
        if not all(state.get(k) and state["versions"].get(k)
                   and event.get("versions", {}).get(k) == state["versions"][k] for k in ("brief", "topology")):
            continue
        if "candidate" in event.get("published", []):
            attempts.clear()
        # ToolNode validation errors and legacy free text do not establish a trial.
        elif event.get("note", "").startswith(("unknown · ", "infeasible · ")):
            attempts.setdefault(event["turn"], event)
    if not attempts:
        return {}
    first = next(iter(attempts.values()))
    trial = dict(未提交次数=len(attempts), 首轮=first["turn"])
    if metrics := _measurements(first["note"]):
        trial["首轮实测"] = metrics
    if first["note"].startswith("unknown"):
        trial["首轮结果"] = "本次未找到候选，不能据此判定约束冲突。"
    return trial


NO_PROGRESS_LIMIT = 24


def signals(state: dict) -> dict:
    role = state["role"]
    hints = {}
    remaining = NO_PROGRESS_LIMIT - state.get("turn", 0) + state.get("progress", 0)
    if remaining <= NO_PROGRESS_LIMIT // 2:
        hints["无新成果剩余轮次"] = max(remaining, 0)
        hints["提醒"] = "检索、重复核查和交接不重置上限。优先利用已有依据完成当前成果，有具体障碍及时退修。"
    assigned = [q["id"] for q in state["issues"] if q["target"] == role]
    if assigned:
        hints["本人待答"] = assigned
    for q in state.get("awaiting", []):
        if reviewer(q, role):
            stale = stale_product(state, q)
            hints.setdefault("答复依据已失效" if stale else "本人可复核", []).append(q["id"])

    if role == "lead" and state.get("candidate"):
        report = state.get("review") or {}
        if report.get("candidate_id") != state["candidate"]["id"]:
            hints["候选待复核"] = state["candidate"]["id"]
        elif not report.get("ok"):
            hints["候选复核未通过"] = state["candidate"]["id"]

    trial = _attempts(state)
    if trial:
        hints["本版试排"] = trial
        suggested = [e["id"] for e in state["site"].get("entrances", []) if e.get("role") == "suggested"]
        if suggested:
            hints["接驳复核"] = dict(
                建议点=suggested,
                核对="保留接驳点、服务方向和委托限制。求解器从建议点向外门核验直线接驳，"
                     "点坐标本身不限定门位或房间贴边。声称无法共墙前先对照 frontier.anchors[].occupied "
                     "所示局部共墙，另核接驳距离、方向与分流。局部通过不代表整层成立。")
    elapsed = state["turn"] - state["progress"]
    if elapsed >= 12:
        hints["连续未更新设计成果轮数"] = elapsed
    recent = state.get("recent", [])
    repeated = recent and recent[-1] in recent[:-1]
    if repeated:
        hints["近期重复动作"] = "最近一次动作已在相同成果下出现过。"
    if trial.get("未提交次数", 0) >= 2 or elapsed >= 12 or repeated:
        hints["可协商"] = "可对照已试策略和失败证据，评估换法、跨专业复核或提请协调。"
    return hints
