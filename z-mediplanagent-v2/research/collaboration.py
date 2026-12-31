"""Export a local, self-contained timeline. Only read public events and receipt metadata."""
import argparse
from contextlib import closing
from html import escape
import json
from pathlib import Path
import re
import sqlite3
from string import Template

RUNS = Path(__file__).resolve().parents[1] / "workspace" / "langgraph"
ROLES = {"lead": "Lead", "analyst": "Analyst", "topology": "Topology", "layout": "Layout",
         "operator": "人工", "user": "人工"}
ACTIONS = {
    "find_evidence": "定位资料", "read_evidence": "核查依据", "record_decision": "登记决定",
    "check_program": "核对委托", "search_knowledge": "检索依据", "publish_brief": "提交房表",
    "prediction_dictionary": "查询语义词典", "predict_access": "预测空间联系", "lookup_access": "补查人员直通排序",
    "publish_topology": "提交空间关系", "solve": "几何试排", "inspect_plan": "独立复核",
    "transfer": "交接", "pause": "暂停", "finish": "完成", "resume": "人工恢复",
    "feedback": "人工反馈", "invalid": "调用被拒",
}
PRODUCTS = {"brief": "房表", "topology": "拓扑", "prediction": "预测", "candidate": "候选",
            "review": "复核", "evidence": "证据", "references": "资料", "decisions": "决定"}
FIELDS = set(("知识索引 专业决定 依据失效 通行诊断 委托 本轮任务 未决问题 必要通行条件 委托行程序列 有效版本 版本 已失效需重做 纠错 已检索 "
              "委托核算 本地证据 固定房表要求 场地 当前候选 近期操作 任务来源 团队进展 工作记忆 "
              "布局反馈 待复核 近期交接 协作提示 本版接面变化").split()) | set(PRODUCTS)
STATUS = {"ok": "已接收", "delivery_unknown": "送达未明"}
LABELS = {"paused": "已暂停", "completed": "已结束", "running": "执行中", "stopped": "已封存"}


def public(value):
    """Only use on public decision text, never on the request, private library or raw response."""
    text = str(value)
    if re.search(r"(?i)api[_ -]?key|authorization|bearer\s|sk-[\w-]{10,}|reasoning_content|<think>|[a-f0-9]{64}", text):
        return "含敏感字段，已省略"
    return escape(text)


def receipts(task, audit):
    replay = {}
    if audit:
        rows = json.loads(audit.read_bytes())
        for row in rows:
            if (row.get("thread_id") != task.name or type(row.get("turn")) is not int
                    or not isinstance(row.get("role"), str) or not isinstance(row.get("digest"), str)):
                raise ValueError("复核记录与任务不符或缺少回执标识")
        replay = {(row["turn"], row["role"]): row for row in rows}
        if len(replay) != len(rows):
            raise ValueError("重复的复核记录")
    # Read only the usage and shape of public tool calls. Do not deserialize model messages.
    query = """
    SELECT turn, role, digest, status,
        CASE WHEN json_valid(CAST(answer AS TEXT))
             THEN json_extract(CAST(answer AS TEXT), '$.usage_metadata') END,
        CASE WHEN json_valid(CAST(answer AS TEXT))
             THEN json_array_length(CAST(answer AS TEXT), '$.tool_calls[0].args.placements') END
    FROM ds1_requests WHERE thread_id=? ORDER BY turn
    """
    path = (task / "requests.sqlite").resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        manifests = {}
        if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='request_parts'").fetchone():
            for turn, raw in db.execute("SELECT turn, manifest FROM request_parts WHERE thread_id=?", (task.name,)):
                manifests[turn] = json.loads(raw)
        calls = {}
        for turn, role, digest, status, raw, placements in db.execute(query, (task.name,)):
            part = manifests.get(turn, {})
            origin = "发送清单" if part.get("schema") == 1 else "未记录输入"
            check = replay.get((turn, role))
            if check is not None:
                if not digest or check["digest"] != digest:
                    raise ValueError("复核记录与请求摘要不符")
                matched = (check.get("matches") or [False])[-1] is True
                origin, part = ("重建一致", check) if matched else ("重建不符", {})
            usage = json.loads(raw) if raw else {}
            calls[turn, role] = dict(turn=turn, role=role, status=status, placements=placements,
                                     usage=usage, part=part if origin != "未记录输入" else {}, origin=origin)
    if replay.keys() - calls.keys():
        raise ValueError("复核记录与任务轮次或角色不符")
    return calls


def versions(items):
    return " · ".join(f"{PRODUCTS[k]} v{v}" for k, v in items.items() if k in PRODUCTS and type(v) is int)


def line(label, value):
    return f"<p><b>{public(label)}</b>{public(value)}</p>" if value else ""


def incoming(call):
    part, usage = call["part"], call["usage"]
    text = line("请求", f'{STATUS.get(call["status"], "服务失败")} · {call["origin"]}')
    if part:
        text += line("输入项", "、".join(PRODUCTS.get(k, k) for k in part["fields"] if k in FIELDS))
        text += line("可用工具", "、".join(k for k in part["tools"] if k in ACTIONS))
        text += line("请求规模", f'{part["bytes"]:,} 字节 · 携带 {part["receipts"]} 条工具回执')
        text += line("当时未决", "、".join(q for q in part.get("issues", []) if re.fullmatch(r"Q\d+", q)))
    if usage:
        text += line("模型用量", f'输入 {usage["input_tokens"]:,} · 输出 {usage["output_tokens"]:,} tokens')
    else:
        text += line("模型用量", "未返回，未计入合计")
    return text


def result_text(event):
    action = event["action"]
    note = event.get("note", "")
    if action in ("resume", "feedback"):
        return "人工介入，原文仅保留在任务记录中。"
    if action in ("prediction_dictionary", "check_program"):
        return "已记录工具返回，原始资料不展开。"
    if action == "search_knowledge":
        return "已返回资料定位，尚未核验原文。" if event.get("published") else "未取得新定位。"
    if action == "predict_access" and event.get("published"):
        return "已取得候选排序，仍需结合通行要求判断。"
    if action in ACTIONS:
        return note
    return "未识别事件，内容不展开。"


def resolution(event):
    items = []
    for key, decision in event.get("rulings", {}).items():
        items.append((key, "总设计师裁决", decision))
    for key in event.get("refer", []):
        items.append((key, "原编号改派", ROLES.get(event["target"], "—") + " · " + event["note"]))
    for key, response in (event.get("answers") or {}).items():
        items.append((key, "已答复", response))
    for key, proof in (event.get("checks") or {}).items():
        items.append((key, "复验关闭", proof))
    for key in event.get("reopen", []):
        items.append((key, "原编号退修", event.get("note")))
    for key in event.get("resolved", []):
        if key not in (event.get("answers") or {}) and key not in (event.get("checks") or {}):
            label = "已答复" if "answers" in event else "标记关闭"
            items.append((key, label, "未记录单独复验"))
    return items


def issue_board(state):
    records = {}
    for e in state["events"]:
        if e.get("issue"):
            records[f'Q{e["turn"]}'] = dict(source=e["role"], target=e.get("target"), owner=e.get("owner"),
                                            problem=e["issue"], history=[], status="待核")
        for key, status, note in resolution(e):
            if key in records:
                if key in e.get("refer", ()):
                    records[key].update(target=e["target"], owner=e["target"])
                records[key]["status"] = status
                records[key]["history"].append((f'第 {e["turn"]} 轮 · {status}', note))
    for key, status in (("issues", "未解决"), ("awaiting", "待复核")):
        for item in state.get(key, []):
            entry = records.setdefault(item["id"], dict(item, history=[]))
            entry["status"] = status
            if item.get("response") and not entry["history"]:
                entry["history"].append(("答复", item["response"]))
    rows = []
    for key, item in records.items():
        source = ROLES.get(item.get("source"), "—")
        target = ROLES.get(item.get("target"), "—")
        owner = ROLES.get(item.get("owner"), "未另记")
        content = line("原问题", item["problem"])
        content += "".join(line(label, value) for label, value in item["history"])
        rows.append(f'<details><summary><strong>{public(key)}</strong><span>{source} → {target}</span>'
                    f'<span>责任人　{owner}</span><em>{item["status"]}</em></summary>'
                    f'<div class="body">{content}</div></details>')
    return "".join(rows) or "<p>本次未登记问题。</p>"


def event_row(e, call, active):
    role, action = e["role"], e["action"]
    who = ROLES.get(role, "—")
    kind = "人工" if who == "人工" else ("交接" if action == "transfer" else "工具")
    if action in ("pause", "finish", "invalid", "missing"):
        kind = "运行"
    title = ACTIONS.get(action, "未找到对应事件")
    if action == "transfer":
        title = "交给 " + ROLES.get(e.get("target"), "—")
    if action == "solve" and "attempt_limit" in e.get("note", ""):
        title += " · 达到搜索上限"
    if e.get("issue"):
        title += f' · Q{e["turn"]}'
    if e.get("reopen"):
        title += " · 退修 " + "、".join(e["reopen"])
    for field, label in (("refer", "改派"), ("rulings", "裁决"), ("checks", "复核")):
        if e.get(field):
            title += " · " + label + " " + "、".join(e[field])
    details = incoming(call) if call else ""
    details += line("执行前有效", versions(active))
    if action == "solve" and call and type(call["placements"]) is int:
        details += line("指定接面", f'{call["placements"]} 组')
    if action in ACTIONS and kind == "工具":
        details += line("执行工具", action)
    details += line("交接说明" if action == "transfer" else "事件记录", result_text(e))
    details += line("归因", e.get("attribution"))
    if e.get("issue"):
        details += line("新增问题", e["issue"]) + line("责任人", ROLES.get(e.get("owner")))
    for key, label, note in resolution(e):
        details += line(f"{key} · {label}", note)
    # Version counters remain in the event after invalidation. Only actual publications restore validity.
    products = ("brief", "prediction", "topology", "candidate", "review")
    if action == "record_decision":
        invalid = {k: active.pop(k) for k in e.get("invalidated", []) if k in active and k in products}
        if invalid:
            details += line("随之失效", versions(invalid))
    for key in e.get("published", []):
        version = e.get("versions", {}).get(key)
        if key not in PRODUCTS or type(version) is not int or version == active.get(key):
            continue
        if key in products:
            invalid = {k: active.pop(k) for k in products[products.index(key) + 1:] if k in active}
            details += line("随之失效", versions(invalid))
        active[key] = version
        details += line("发布", versions({key: version}))
        title += f" · v{version}"
    changes = e.get("changes") or (call["part"].get("changes") if call else None)
    if isinstance(changes, list):
        details += line("成果变动", "\n".join(change for change in changes if isinstance(change, str)))
    tokens = call["usage"].get("total_tokens") if call else None
    cost = f"{tokens:,}" if tokens is not None else "—"
    return (f'<details data-role="{who}" data-kind="{kind}"><summary><strong>{int(e["turn"]):02}</strong>'
            f'<span>{who}</span><span>{public(title)}</span><em>{cost}</em></summary>'
            f'<div class="body">{details}</div></details>')


def render(task, audit=None):
    state = json.loads((task / "result.json").read_bytes())
    calls = receipts(task, audit)
    groups = []
    for role in ["all", "lead", "analyst", "topology", "layout"]:
        rows = [c for c in calls.values() if role == "all" or c["role"] == role]
        numbers = [sum(c["usage"].get(label + "_tokens", 0) for c in rows)
                   for label in ("input", "output", "total")]
        cols = "".join(f"<td>{n:,}</td>" for n in [len(rows), *numbers])
        groups.append(f'<tr><th>{ROLES.get(role, "合计")}</th>{cols}</tr>')
    active, timeline = {}, []
    remaining = calls.copy()
    for event in state["events"]:
        call = remaining.pop((event["turn"], event["role"]), None)
        timeline.append(event_row(event, call, active))
    for (turn, role), call in remaining.items():
        timeline.append(event_row(dict(turn=turn, role=role, action="missing"), call, {}))
    covered = sum(bool(c["part"]) for c in calls.values())
    known = sum(bool(c["usage"]) for c in calls.values())
    unknown = sum(c["status"] == "delivery_unknown" for c in calls.values())
    failed = sum(c["status"] not in STATUS for c in calls.values())
    human = sum(e["role"] in ("operator", "user") for e in state["events"])
    template = Template(Path(__file__).with_suffix(".html").read_text(encoding="utf-8"))
    return template.substitute(
        task=escape(task.name), status=LABELS.get(state["status"], "待核"), round=int(state["turn"]),
        count=len(calls), covered=covered, known=known, human=human, unknown=unknown, failed=failed,
        open=len(state.get("issues", [])), waiting=len(state.get("awaiting", [])),
        summary="".join(groups), issues=issue_board(state), events="".join(timeline))


def export(task, output, audit=None):
    if output.suffix.lower() != ".html" or output.resolve().is_relative_to(task.resolve()):
        raise ValueError("请将报告另存为任务目录之外的新 .html 文件")
    html = render(task, audit)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(html)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--audit", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.task):
        parser.error("任务编号格式有误")
    if args.output.resolve().is_relative_to(RUNS.resolve()):
        parser.error("请将报告存放在 workspace/langgraph 之外")
    export(RUNS / args.task, args.output, args.audit)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
