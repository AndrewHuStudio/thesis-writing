"""Temporary, same-brief graph fragments. Only the merged graph can be solved."""

from core.tools import Tool, ToolError, object_schema
from .group_brief import current, make, BASE, BRIEF, NAME, POS, seq
from .traffic_intent import MODES, HUB, GATE

PARTS = "traffic_sections"
LINE = {"type": "string", "minLength": 1, "maxLength": 240}
TEXT = {"type": "string", "maxLength": 240}


def upsert(a, read):
    b = current(read, BRIEF, a["brief_revision"])
    sources = b["sources"] | {BRIEF: a["brief_revision"]}
    _, previous = read([PARTS])[PARTS]
    sections = dict(previous["sections"]) if previous and previous["sources"] == sources else {}
    if not a["groups"] and not a["links"] and not a["hubs"]:
        if a["section"] not in sections:
            raise ToolError("empty", "无对应分段")
        del sections[a["section"]]
    else:
        sections[a["section"]] = a
    merged = merge(sections)
    if "clinical" in b:
        from .traffic_intent import internal_rooms
        from .clinical import counters

        restricted = internal_rooms(b)
        windows = counters(b["clinical"])
        blocked = set()
        bad = set()
        # A legacy draft can have errors in several unrelated fragments.
        # Reject violations in the submitted fragment, recheck the whole in organize.
        for e in merge({a["section"]: a})["links"]:
            if e["mode"] in ("patient", "open"):
                blocked.update(({e["a"]} | set(e["targets"].split())) & (restricted | windows))
            elif e["mode"] == "window":
                bad.update(set(e["targets"].split()) - windows)
        if blocked or bad:
            raise ToolError(
                "permissions",
                f"患者门误入内部 {sorted(blocked)}，非窗口目标 {sorted(bad)}。"
                f"柜台 {sorted(windows)} 用 window 和 work，内部工作房仅接工作门或专用门。",
            )
    owners = {}
    for row in merged["groups"]:
        for k in row["rooms"].split():
            if k not in b["problem"]["rooms"]:
                raise ToolError("unknown", k)
            if k in owners:
                raise ToolError("duplicate", k + " 已在 " + owners[k])
            owners[k] = row["id"]
    return make(
        sources,
        sections=sections,
        decision=a["decision"],
        missing=sorted(b["problem"]["rooms"].keys() - owners.keys()),
    )


def merge(sections):
    groups = []
    links = []
    hubs = []
    gates = []
    for name, a in sections.items():
        hubs.extend(a["hubs"])
        gates.extend(a["entrances"])
        ids = set()
        for line in a["groups"]:
            if not line.strip():
                raise ToolError("group", "组名后列清房号")
            group, *rooms = line.split()
            ids.update(rooms)
            if not rooms:
                raise ToolError("group", line)
            tags = {
                k: " ".join(t for t in a[k].split() if t in rooms)
                for k in ("waiting", "through", "distribution")
            }
            groups.append(dict(id=group, rooms=" ".join(rooms), **tags))
        extras = set((a["waiting"] + " " + a["through"] + " " + a["distribution"]).split()) - ids
        if extras:
            raise ToolError("unknown waiting", str(sorted(extras)))
        for line in a["links"]:
            fields = line.split()
            if len(fields) < 3 or fields[1] not in MODES:
                raise ToolError(
                    "syntax", line + " 应为 起点 mode 目标1 目标2。可用 " + str(list(MODES))
                )
            src, mode, *targets = fields
            links.append(
                dict(
                    id=src + "-" + mode,
                    a=src,
                    mode=mode,
                    targets=" ".join(targets),
                    basis=a["decision"],
                )
            )
    return dict(groups=groups, hubs=hubs, entrances=gates, links=links)


def issues(sections, brief):
    # Return all independently observable omissions together, including incomplete
    # forward references. Never infer a missing door or change transit status.
    from .clinical import counters
    from .traffic_intent import decode_graph, bind_brief, preflight, internal_rooms

    a = merge(sections)
    rooms = brief["problem"]["rooms"]
    transit = {k for v in a["groups"] for k in (v["through"] + " " + v["distribution"]).split()}
    hubs = {v["id"] for v in a["hubs"]}
    ids = set(rooms) | hubs
    access = set()
    contacts = set()
    windows = set()
    restricted = internal_rooms(brief) | counters(brief["clinical"])
    forbidden = set()
    service = set()
    missing = set()
    for e in a["links"]:
        for b in e["targets"].split():
            src = e["a"]
            missing.update({src, b} - ids)
            if e["mode"] in {"patient", "open"}:
                forbidden.update({src, b} & restricted)
            if e["mode"] == "window":
                windows.add(b)
            if e["mode"] == "serves":
                service.add(src)
            if e["mode"] in {"open", "work", "patient", "disposal", "supply"}:
                contacts.update([src, b])
                if src in transit | hubs:
                    access.add(b)
                if b in transit | hubs:
                    access.add(src)
    saved = {k for v in a["groups"] for k in v["rooms"].split()}
    rows = {
        "误开患者门的工作或窗口房间": forbidden,
        "仍待定义端点": missing,
        "孤立交通节点": hubs - contacts,
        "没有直接接入交通或可穿行候诊的房号": saved - transit - access,
        "缺患者窗口": saved & counters(brief["clinical"]) - windows,
        "误作窗口": windows - counters(brief["clinical"]),
        "未标用途的候诊": {k for k in saved if "候诊" in rooms[k]["name"]}
        - {k for v in a["groups"] for k in v["waiting"].split()},
        "分配候诊缺服务": {k for v in a["groups"] for k in v["distribution"].split()} - service,
    }
    result = {k: sorted(v) for k, v in rows.items() if v}
    from collections import defaultdict

    declarations = defaultdict(list)
    for section, record in sections.items():
        for line in record["links"]:
            src, mode, *targets = line.split()
            for dst in targets:
                declarations[f"{src}-{mode}/{dst}"].append([section, line])
    repeated = {k: v for k, v in declarations.items() if len(v) > 1}
    if repeated:
        result["重复声明与原行"] = repeated
    from layout_engine.clinical_access import role

    demands = defaultdict(set)
    for t in brief["problem"]["trips"]:
        who = role(t["role"])
        demands[who].update(set(t["stops"]) & saved)
    for who in demands:
        connected = set()
        for e in a["links"]:
            if who not in MODES[e["mode"]] or e["mode"] in {"serves", "different_path"}:
                continue
            for dst in e["targets"].split():
                if e["a"] in transit | hubs:
                    connected.add(dst)
                if dst in transit | hubs and e["mode"] != "window":
                    connected.add(e["a"])
        missing_stops = demands[who] - transit - connected
        if missing_stops:
            result[who + " 行程站点缺直达交通的权限或窗口"] = sorted(missing_stops)
    required = {v["id"] for v in brief["problem"]["layout_site"]["entrance_anchors"]}
    gates = [e["gate"] for e in a["entrances"]]
    if sorted(gates) != sorted(required):
        result["入口待补或重复"] = {k: gates.count(k) for k in required if gates.count(k) != 1}
    if saved == set(rooms):
        try:
            g, _ = decode_graph(a, brief["problem"])
            bind_brief(g, brief)
            preflight(brief["problem"], g)
        except ToolError as exc:
            result["合并检查"] = str(exc)[:400]
    misses = saved - transit - access
    for e in a["links"]:
        if (
            e["a"] in saved - transit
            and len(set(e["targets"].split()) & misses) >= 2
            and e["mode"] in {"patient", "work", "open"}
        ):
            result.setdefault("下列起点不可穿行，须核实用途或新增交通节点", []).append(e["a"])
    return result


def snapshot(store):
    rev, record, stale = store.describe([PARTS])[PARTS]
    if not record or stale:
        return dict(revision=rev)
    return dict(
        revision=rev,
        issues=issues(record["sections"], store.read([BRIEF])[BRIEF][1]),
        missing=record["missing"],
        saved={
            k: dict(
                groups=v["groups"],
                entrances=v["entrances"],
                hubs=[h["id"] for h in v["hubs"]],
                waiting=v["waiting"],
                links=v["links"],
                through=v["through"],
                distribution=v["distribution"],
            )
            for k, v in record["sections"].items()
        },
    )


SAVE = Tool(
    "save_traffic_section",
    "一批提交若干组。section 同名整段替换，允许尚未提交的跨段目标。每个 groups 字符串为 组名 房号1 房号2；每个 links 字符串为 起点 mode 目标1 目标2。",
    object_schema(
        **BASE,
        brief_revision=POS,
        section=NAME,
        groups=seq(LINE, 0, 25),
        waiting=TEXT,
        through=TEXT,
        distribution=TEXT,
        hubs=seq(HUB, 0, 25),
        links=seq(LINE, 0, 100),
        entrances=seq(GATE, 0, 8),
    ),
    upsert,
    publishes=PARTS,
)


def adjust(a, read):
    previous = current(read, PARTS, a["expected_revision"])
    row = previous["sections"].get(a["section"])
    if row is None:
        raise ToolError("section", "指定一段已提交的 section")
    updated = dict(row, decision=a["decision"], expected_revision=a["expected_revision"])
    for field in ("waiting", "through", "distribution"):
        value = a[field].strip()
        if value not in ("-", ""):
            updated[field] = "" if value == "!" else value
    lines = list(row["links"])
    missing = set(a["remove"]) - set(row["links"])
    if missing:
        raise ToolError("line", str(sorted(missing)))
    for line in a["remove"]:
        if line not in lines:
            raise ToolError("line", "该关系行已移除 " + line)
        lines.remove(line)
    updated["links"] = lines + a["add"]
    return upsert(updated, read)


ADJUST = Tool(
    "adjust_traffic_section",
    "修改已存一段，add 增加关系行，remove 必须逐字匹配原行。waiting、through、distribution 不变填 - 或空串，清空必须填 !，其余字段保留。",
    object_schema(
        **BASE,
        section=NAME,
        waiting=TEXT,
        through=TEXT,
        distribution=TEXT,
        add=seq(LINE, 0, 60),
        remove=seq(LINE, 0, 60),
    ),
    adjust,
    publishes=PARTS,
)
