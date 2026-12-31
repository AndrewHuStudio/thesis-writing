"""Advisory facts derived from the active project. No decisions or state updates."""
from collections import Counter
from itertools import pairwise

from infrastructure.data import Denied, decode
from services.documents.spatial_program import room_area_range
from services.geometry.face_capacity import perimeter_shortages
from services.geometry.inputs import ACTORS, DOORS, read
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


def _rejected_topology(state, rooms, event):
    """Optimistic reachability on the author's last failed call. Never bind or repair an entry."""
    if not rooms or not event:
        return
    if (event["action"] != "publish_topology" or event.get("role") != "topology" or event.get("published")
            or event.get("versions", {}).get("brief") != state["versions"].get("brief")):
        return
    try:
        call = state["history"]["topology"][-1][0]["tool_calls"][0]["function"]
        if call["name"] != "publish_topology":
            return
        args = decode(call["arguments"])
        access = {r["id"]: set(r.get("access", ())) for r in rooms}
        neighbors = {key: set() for key in access}
        unauthorized = []
        bindings = Counter(row["id"] for row in args["entrances"])
        entries = {row["room"] for row in args["entrances"]}
        counts = Counter(link["kind"] for link in args["links"])
        for i, link in enumerate(args["links"]):
            if link["kind"] in DOORS:
                a, b = link["a"], link["b"]
                neighbors[a].add(b)
                neighbors[b].add(a)
                for actor in sorted(ACTORS.intersection(link.get("actors", ()))):
                    if denied := [r for r in (a, b) if actor not in access[r]]:
                        unauthorized.append(dict(index=i, rooms=[a, b], actor=actor, denied=denied))
    except (KeyError, IndexError, TypeError, Denied):
        return
    reached = entries.intersection(neighbors)
    pending = list(reached)
    while pending:
        for room in neighbors[pending.pop()] - reached:
            reached.add(room)
            pending.append(room)
    missing = [k for k in neighbors if k not in reached]
    repeated = [k for k, n in bindings.items() if n > 1 and isinstance(k, str)]
    try:
        shortages = perimeter_shortages(read(state["site"], state["brief"], args))
    except (KeyError, TypeError, ValueError, Denied, OverflowError):
        shortages = []
    if missing or repeated or shortages or unauthorized:
        return dict(轮次=event["turn"], 重复入口=repeated[:12], 间接关系数=counts["indirect"],
                    从入口至多可达=len(reached), 室内总数=len(neighbors), 不可达示例=missing[:12],
                    没有通行门或入口=sum(not neighbors[k] for k in missing),
                    矩形接面超限=shortages[:8], 越权关系=unauthorized[:8],
                    核对="仅诊断上次未提交的提案。暂计全部拟议入口并忽略权限，每个场地入口仍须恰好绑定一次。"
                         "间接到达需有连续的通行门或受控门，不能代替门。面积下界只针对当前每室单矩形和角柱。"
                         "字段或权限错误可能使接面检查无法执行，空表不代表通过。若缺少交通空间或必要的通行权限，"
                         "先与 Analyst 核对房表，避免把整组开口集中到候诊区。")


def window_cycle(state):
    """Find alternating window and door failures on the same interface, within one handoff."""
    if state["role"] != "topology":
        return []
    recent = {}
    for event in reversed(state["events"]):
        if event["action"] in ("transfer", "feedback") or event.get("published"):
            break
        if event["action"] != "publish_topology" or event.get("role") != "topology":
            continue
        try:
            note = event["note"]
            issue = decode(note[note.index("{"):])["conflict"]
            code = issue["code"]
            if code == "journey_window_as_door":
                a, b = issue["rooms"]
            elif code == "journey_no_door_path":
                a, b = issue["a"], issue["b"]
            else:
                continue
            if not isinstance(a, str) or not isinstance(b, str) or a == b:
                continue
        except (ValueError, KeyError, TypeError, Denied):
            continue
        rows = recent.setdefault(frozenset((a, b)), [])
        rows.append((code, event["turn"]))
        if len(rows) == 3 and rows[0][0] == rows[2][0] != rows[1][0]:
            return [turn for _, turn in reversed(rows)]
    return []


NO_PROGRESS_LIMIT = 24


def signals(state: dict) -> dict:
    role = state["role"]
    hints = {}
    brief = state.get("brief") or {}
    rooms = brief.get("rooms", [])
    journeys = brief.get("journeys", [])
    windows = {frozenset((w["room"], w["peer"])) for j in journeys for w in j.get("windows", ())}
    if windows:
        crossings = [dict(journey=j["id"], actor=j["actor"], rooms=[a, b]) for j in journeys
                     for a, b in pairwise(j.get("stops", ())) if frozenset((a, b)) in windows]
        if crossings:
            hints["窗口与连续站序"] = dict(待核对=crossings[:12],
                核对="传递窗不计通行。两侧若列为连续站点，需另有授权门路。若实际仅为窗口交付，"
                     "由 Analyst 核对交接对象及站序，保留业务要求。不要反复增删同一对房间的门。")
    if role == "topology" and state["events"]:
        if rejected := _rejected_topology(state, rooms, state["events"][-1]):
            hints["未提交拓扑"] = rejected
    elif role in ("lead", "analyst") and not state.get("topology") and state["events"]:
        previous = next((e for e in reversed(state["events"])
                         if e.get("role") == "topology" and e.get("action") != "transfer"), None)
        if previous and previous.get("versions") == state["versions"]:
            rejected = _rejected_topology(state, rooms, previous)
            if rejected and rejected["矩形接面超限"]:
                hints["前序接面超限"] = dict(上次提案轮次=previous["turn"],
                    按单矩形和角柱复核=rejected["矩形接面超限"],
                    核对="未发布提案的门路超出可用墙长。请同时复核整层交通面积归属与组团服务范围，不据此直接放宽面积。")
    if turns := window_cycle(state):
        hints["窗口往返退修"] = dict(轮次=turns,
            核对="同一接面在窗口兼门与无通路之间反复。暂不重交拓扑，交接后再评议。"
                 "请与 Analyst 或 Lead 核对站序和整层交通空间，保留待解决的接面问题。")
    if rooms and all(type(r.get(k)) in (float, int) for r in rooms for k in ("min_area", "max_area")):
        hints["房表实算"] = dict(室内空间数=len(rooms), 室内净面积合计平方米=room_area_range(rooms),
                              核对="按现版室内条目相加。若文字与逐项数据有差异，以逐项数据复核。另核建筑面积、交通和墙柱。")
    actors = {actor for room in rooms for actor in room.get("access", [])}
    trips = Counter(trip["actor"] for trip in journeys if trip.get("actor"))
    if missing := sorted(actors - trips.keys()):
        hints["行程覆盖"] = dict(已声明=dict(trips), 有权限但无专项行程=missing,
                             核对="有通行权限不代表已核验实际行程。依据委托复核缺口，未提供的站序保留待核。")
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
    elif (role in {"lead", "layout", "topology"} and state.get("brief")
          and (state.get("topology") or {}).get("links") and not state.get("candidate")):
        last = next((e for e in reversed(state["events"]) if e["action"] == "solve"
                     and e.get("note", "").startswith(("unknown · ", "infeasible · "))), None)
        if last and any(last.get("versions", {}).get(k) and last["versions"][k] != state["versions"].get(k)
                        for k in ("brief", "topology")):
            hints["跨版试排"] = dict(上次轮次=last["turn"],
                核对="旧版搜索不能证明现版不可行。未列差异不代表关系相同，核对现行房间对、门型、权限与候诊服务，按现版重新试排。"
                     "场地标为建议的接驳点不限定门位或房间贴边。")
    if trial:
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
