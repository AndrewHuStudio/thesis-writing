"""Editable programme overlay. Only explicit instructions can create a relation."""

from copy import deepcopy
from collections import defaultdict
import networkx as nx

from core.tools import Tool, ToolError, object_schema
from layout_engine.clinical_access import role
from layout_engine.site import anchors
from .clinical import counters
from .group_brief import BASE, BRIEF, POS, current, make, seq
from .traffic_sections import PARTS, LINE
from .traffic_intent import MODES, internal_rooms


def blank(brief, revision):
    rooms = brief["problem"]["rooms"]
    return make(
        brief["sources"] | {BRIEF: revision}, decision="未设计", sections={},
        groups={k: r["service"] for k, r in rooms.items()}, uses={}, hubs={}, gates={},
        links={}, serial=0, missing=sorted(rooms), changes={}, pending=[], lines=0,
    )


def needs(brief):
    p = brief["problem"]
    from layout_engine.patient_access import destinations

    required = {k: {"staff"} for k in p["rooms"]}
    for k in destinations(p) | set(brief.get("patient_destinations", ())):
        required[k].add("patient")
    for trip in p["trips"]:
        for k in trip["stops"]:
            if k in required:
                required[k].add(role(trip["role"]))
    for k in counters(brief["clinical"]):
        required[k].update(("window", "patient"))
    return required


def parse_hub(words):
    if len(words) != 6:
        raise ToolError("hub", "hub ID 组名 最小面积 最大面积 短边 名称")
    key, group, lo, hi, side, name = words
    try:
        lo, hi, side = map(float, (lo, hi, side))
    except ValueError as exc:
        raise ToolError("hub", f"{key} 面积和短边请用数字") from exc
    if not (8 <= lo <= 400 and lo <= hi <= 500 and 2.4 <= side <= 20):
        raise ToolError("size", f"{key} 面积 8–400 至 ≤500，短边 2.4–20，且下限≤上限")
    if side * side > hi:
        raise ToolError("size", f"{key} 短边平方超过面积上限")
    return dict(id=key, group=group, minimum=lo, maximum=hi, short=side, name=name)


def apply_line(d, line, origin):
    fields = line.split()
    if not fields:
        raise ToolError("syntax", "空行")
    op, *args = fields
    if op == "hub":
        if args and args[0] in d["groups"]:
            raise ToolError("room", "房表中的节点已存在，删掉全部用既有房号定义的 hub 行，直接引用房号")
        hub = parse_hub(args)
        d["hubs"][hub["id"]] = hub
    elif op == "gate" and len(args) == 2:
        d["gates"][args[0]] = args[1]
    elif op == "gate":
        raise ToolError("gate", "gate 入口名 节点ID，仅两个参数，不能写组名")
    elif op in {"del", "clear"} and args:
        if len(args) == 2 and args[0] == "gate":
            args = args[1:]
            if args[0] not in d["gates"]:
                raise ToolError("gate", f"未设置该入口 {args[0]}")
        for key in args:
            for table in ("links", "hubs", "gates"):
                if key in d[table]:
                    del d[table][key]
                    break
            else:
                raise ToolError("unknown", "不存在 " + key)
    elif op in {"dist", "through", "wait", "room", "group"} and args:
        if op == "group":
            group, *args = args
            if not args or group in {"public", "back"}:
                raise ToolError("group", "group 新组名 房号…，public/back 只给交通节点")
        for key in args:
            if key not in d["groups"]:
                raise ToolError("room", "未知房号 " + key)
            if op == "group":
                d["groups"][key] = group
            elif op == "room":
                d["uses"].pop(key, None)
            else:
                d["uses"][key] = op
    else:
        replace_id = None
        if op == "set" and args:
            replace_id, *fields = args
            if replace_id not in d["links"]:
                raise ToolError("unknown", "不存在关系 " + replace_id)
        level = "must"
        if fields and fields[0] in {"prefer", "must"}:
            level, *fields = fields
        if len(fields) >= 3 and fields[0] in MODES and fields[1] not in MODES:
            fields[0], fields[1] = fields[1], fields[0]
        if len(fields) < 3 or fields[1] not in MODES:
            raise ToolError("syntax", "起点 mode 目标…，可用 " + " ".join(MODES))
        a, mode, *targets = fields
        if replace_id and len(targets) != 1:
            raise ToolError("target", "set 只改一条，新增目标请另写一行")
        if len(set(targets)) != len(targets):
            raise ToolError("duplicate", "单行目标重复 " + line)
        for b in targets:
            if not replace_id:
                existing = next((key for key, entry in d["links"].items()
                                 if (entry["mode"], entry["level"]) == (mode, level)
                                 and ((entry["a"], entry["b"]) == (a, b)
                                      or mode not in {"serves", "window"}
                                      and (entry["a"], entry["b"]) == (b, a))), None)
                if existing:
                    d["repeated"].append(existing)
                    continue
                d["serial"] += 1
            key = replace_id or f"R{d['serial']}"
            d["links"][key] = dict(
                a=a, b=b, mode=mode, level=level,
                origin=origin | dict(line=line, expanded=len(targets) > 1),
            )


def check(d, brief, local=False):
    p = brief["problem"]
    hubs = d["hubs"]
    groups = set(d["groups"].values())
    rooms = set(p["rooms"])
    nodes = rooms | hubs.keys()
    restricted = internal_rooms(brief)
    windows = counters(brief["clinical"])
    for key, h in hubs.items():
        if key in groups | rooms or key.startswith("@") or key in d["links"] or key in d["gates"]:
            raise ToolError("hub", f"{key} 与组、房、关系或入口编号冲突，另取节点 ID")
        if h["group"] not in groups | {"public", "back"}:
            raise ToolError("group", f"{key} 未定义组 {h['group']}，用 public/back 或 {sorted(groups)}")
    if groups & nodes:
        raise ToolError("group", "组名与节点冲突 " + str(sorted(groups & nodes)))
    for gate, node in d["gates"].items():
        if gate not in ({"main", "staff", "logistics", "waste"} if local else anchors(p)):
            raise ToolError("gate", f"入口名错误 {gate}")
        if node not in nodes:
            raise ToolError("gate", f"{gate} 未定义节点 {node}")
        if gate == "main":
            if node in restricted:
                raise ToolError("gate", f"{node} 内部房间不能作患者入口")
            if not local and (node not in hubs or hubs[node]["group"] != "public"
                              or hubs[node]["minimum"] < p["brief"]["lobby"]):
                raise ToolError("hall", f"{node} 主入口必须接 public，最小面积≥{p['brief']['lobby']}")
    if restricted & d["uses"].keys():
        raise ToolError("access", f"{sorted(restricted & d['uses'].keys())} 内部房不能作候诊交通")
    seen = {}
    for key, link in d["links"].items():
        a, b, mode = (link[k] for k in ("a", "b", "mode"))
        missing = {a, b} - nodes
        if a == b or missing:
            raise ToolError("endpoint", f"{key} {a} {mode} {b} 自连或未定义 {sorted(missing)}，先定义 hub")
        if mode == "window" and (b not in windows or a in restricted):
            raise ToolError("window", f"{key} {a}→{b}，窗口仅可由公共侧指向 {sorted(windows)}")
        if mode in ("open", "patient") and restricted & {a, b}:
            raise ToolError("access", f"{key} {a} {b} 禁止患者进入内部或柜台，核对 work 或 window")
        if mode in ("serves", "window"):
            token = mode, a, b
        else:
            typ = "pass" if mode in {"patient", "open", "work", "return"} else mode
            token = typ, *sorted((a, b))
        if token in seen:
            prev = seen[token]
            was = d["links"][prev]
            raise ToolError("duplicate", f"{key} {a} {mode} {b} 与 {prev} {was['level']} {was['mode']} 重复，"
                            f"要变更等级或权限请用 set {prev} {a} {mode} {b}，不要重新追加")
        seen[token] = key


def contact_issues(d, brief):
    # If two single rectangles touch, a third contacting both by segments
    # must occupy one end of their common wall. Each end fits only one.
    rooms = brief["problem"]["rooms"]
    net = nx.Graph()
    for key, e in d["links"].items():
        if e["level"] != "must" or e["mode"] not in {"patient", "work", "supply", "disposal",
                                                       "return", "open", "window", "wall"}:
            continue
        if all(rooms.get(k, {}).get("parts", 1) == 1 for k in (e["a"], e["b"])):
            net.add_edge(e["a"], e["b"], key=key)
    for a, b in net.edges:
        common = sorted(set(net[a]) & set(net[b]))
        if len(common) > 2:
            options = [(k, net[a][k]["key"], net[b][k]["key"]) for k in common]
            msg = (f"{a}与{b}要求共墙，两端最多容纳两个同时接两者的矩形。"
                   f"冲突(房号,两侧关系) {options}，请取舍冗余直门，兼顾必要接入。")
            yield a, b, msg


def access_issues(d, brief, local=False):
    required = needs(brief)
    transit = {k for k, v in d["uses"].items() if v in {"dist", "through"}} | d["hubs"].keys()
    nets = {who: nx.Graph() for who in ("staff", "patient", "waste", "logistics")}
    service = defaultdict(set)
    windows = defaultdict(set)
    for e in d["links"].values():
        if e["level"] != "must":
            continue
        a, b, mode = (e[k] for k in ("a", "b", "mode"))
        if mode == "serves":
            service[a].add(b)
        elif mode == "window":
            windows[b].add(a)
            # Match building_review.itineraries. The public side is an
            # intermediate node on the way to the service point, never a door.
            nets["patient"].add_edge(a, "$" + b)
        elif mode != "different_path":
            for who in MODES[mode]:
                nets[who].add_edge(a, b)
    for gate, node in d["gates"].items():
        for who in MODES[{"main": "patient", "staff": "work", "logistics": "supply", "waste": "disposal"}[gate]]:
            nets[who].add_edge("@" + gate, node)
    issues = defaultdict(list)
    for who, net in nets.items():
        gate = "main" if who == "patient" else who
        if local and who == "staff" and "staff" not in d["gates"]:
            gate = "main"
        root = "@" + gate
        via = transit | {root}
        reached = nx.node_connected_component(net.subgraph(via), root) if root in net else set()
        for k, need in required.items():
            if who not in need:
                continue
            at_window = who == "patient" and k in windows
            dest = "$" + k if at_window else k
            if dest in reached or (dest in net and set(net[dest]) & reached):
                continue
            if at_window and not windows[k] & transit:
                issues[k].append(f"窗口 ${k} 前的 {sorted(windows[k])} 未声明可穿行，"
                                 "核对候诊用途或调整窗口，serves 不授予通行权")
            elif dest in net and (dest in transit or set(net[dest]) & via):
                issues[k].append(who + "断网")
            else:
                if who == "staff":
                    issues[k].append("staff缺接入，需直接从可达交通或穿行候诊开门，不能借其他功能房通行")
                else:
                    issues[k].append(who + "缺接入")
        if who == "staff":
            for k in sorted(transit - reached):
                issues[k].append("医护交通断开")
    for gate in ("staff", "main"):
        node = d["gates"].get(gate)
        if node and node not in transit and len(required) > 1:
            who = "patient" if gate == "main" else "staff"
            if any(any(x.startswith(who) for x in messages) for messages in issues.values()):
                note = "。局部如决定共用main，del gate staff 可撤销独立医护口" if local and gate == "staff" else ""
                issues[node].insert(0, f"{gate}接在不能中转的功能房{node}，从该口无法到其他空间。"
                                    f"用 gate {gate} 节点ID 改到可中转的交通，现有 {sorted(transit)} 或自行增设" + note)
    for k, need in required.items():
        if "window" in need and k not in windows:
            issues[k].append("缺窗口")
    for item in brief["clinical"]["requirements"]:
        if item["level"] != "must" or item["mode"] != "serves":
            continue
        a, b = item["a"], item["b"]
        if b not in service[a]:
            issues[a].append(f"本版任务书缺必须行 {a} serves {b}，服务起点不能用其他节点替换")
    restricted = internal_rooms(brief)
    for key in d["groups"]:
        if key not in transit and key in nets["staff"] and len(nets["staff"][key]) > 1:
            if any(msg.startswith("staff缺接入") for t in nets["staff"][key] for msg in issues.get(t, [])) and key not in restricted:
                if key in issues:
                    issues[key].append("功能房不能中转；可穿行候诊需明确 through 或 dist，否则另接交通")
    patient = nets["patient"]
    for source, targets in service.items():
        for target in targets:
            if source in windows.get(target, ()) or patient.has_edge(source, target):
                continue
            via = set(patient[source]) & transit if source in patient and source in transit else set()
            if not any(patient.has_edge(k, target) for k in via):
                issues[source].append(f"serves {target} 缺患者直达或经一个交通接入；柜台须由服务起点直接开窗")
    from layout_engine.traffic_review import distribution_branches

    for k, use in d["uses"].items():
        if use == "dist" and not distribution_branches(nets["patient"], k, transit, service[k]):
            issues[k].append("dist需两条不同患者分支及两个对应serves目标，窗口不通行")
    for a, b, msg in contact_issues(d, brief):
        issues[a].append(msg)
    return dict(issues)


def edit(a, read, *, local=False):
    brief = current(read, BRIEF, a["brief_revision"])
    n, previous = read([PARTS])[PARTS]
    if n != a["expected_revision"]:
        raise ToolError("revision_mismatch", f"需要 {PARTS} r{n}")
    d = blank(brief, a["brief_revision"])
    if previous and previous["sources"] == d["sources"]:
        if "serial" not in previous:
            raise ToolError("version", "旧版片段仅供旧接口复查，使用空白项目")
        d = deepcopy(previous)
    d["repeated"] = []
    original = deepcopy(d)
    origin = dict(revision=n + 1, decision=a["decision"])
    for i, line in enumerate(a["lines"], 1):
        try:
            apply_line(d, line, origin | dict(index=i))
        except ToolError as exc:
            raise ToolError(exc.code, f"第{i}行 {line}：{exc}") from exc
    check(d, brief, local)
    changed = {}
    focus = set()
    for table in ("groups", "uses", "links", "gates", "hubs"):
        old, new = original[table], d[table]
        for key in sorted(old.keys() | new.keys()):
            if old.get(key) == new.get(key):
                continue
            changed.setdefault(table, {})[key] = [old.get(key), new.get(key)]
            if table == "links":
                for v in (old.get(key), new.get(key)):
                    if v:
                        focus.update([v["a"], v["b"]])
            else:
                focus.add(key)
    if not changed:
        raise ToolError("unchanged", "与当前设计相同，无需重复提交")
    issues = access_issues(d, brief, local)
    for left, right, _ in contact_issues(d, brief):
        if right in focus:
            focus.add(left)
    services = {d["groups"][k] for k in focus if k in d["groups"]}
    if changed.keys() & {"hubs", "gates"}:
        focus.update(d["hubs"])
    relevant = {k: v for k, v in issues.items() if k in focus or d["groups"].get(k) in services}
    d.update(changes=changed, pending=relevant, missing=sorted(issues), decision=a["decision"],
             lines=d["lines"] + len(a["lines"]))
    return d


EDIT = Tool(
    "edit_traffic", "向当前草稿追加一批明确的关系或局改，整批原子校验。不要重复已提交项。"
    "已有房号直接作为节点，禁止抄写为hub。只给新交通空间写hub，group用public/back或真实组号，短边≥2.4。命令示例（虚构代号，仅说明语法）："
    "['hub N public 40 85 4 分配区','gate main N','N open X01','dist X01',"
    "'X01 patient X02 X03','X01 serves X02 X03','prefer N work X04']。窗口示例：'X01 window X05'，不必再给柜台患者门。"
    "其他例：'group Q X01 X02'，'through X01'，'del R2'，'set R5 N work X04'。"
    "每行一个命令。默认为必须，优先前缀prefer。不必重述 no_patient_door 等限制。",
    object_schema(**BASE, brief_revision=POS, lines=seq(LINE, 1, 36)),
    edit, publishes=PARTS,
)


def compile_graph(d, brief, *, local=False):
    from .traffic_intent import decode_graph, ROLE_SETS
    from layout_engine.traffic import validate_graph

    check(d, brief, local)
    groups = defaultdict(list)
    for k, group in d["groups"].items():
        groups[group].append(k)
    rows = []
    for name, rooms in groups.items():
        rows.append(dict(
            id=name, rooms=" ".join(rooms),
            waiting=" ".join(k for k in rooms if k in d["uses"]),
            through=" ".join(k for k in rooms if d["uses"].get(k) == "through"),
            distribution=" ".join(k for k in rooms if d["uses"].get(k) == "dist"),
        ))
    raw = dict(groups=rows, hubs=list(d["hubs"].values()), links=[],
               entrances=[dict(gate=k, node=v) for k, v in d["gates"].items()])
    g, sizes = decode_graph(raw, brief["problem"], local=local)
    if local:
        for gate in g["relations"]:
            gate.pop("face", None)
    for key, v in d["links"].items():
        mode = v["mode"]
        edge = dict(id=key, a=v["a"], b=v["b"], level=v["level"], roles=MODES[mode],
                    type="door" if mode in ROLE_SETS else mode, source="topology",
                    basis=v["origin"]["decision"], origin=v["origin"])
        if mode == "near":
            edge["limit"] = 12
        if mode == "open":
            edge["width"] = 1.8
        g["relations"].append(edge)
    for req in brief["clinical"]["requirements"]:
        if req["level"] != "must":
            continue
        typ = {"separate": "no_door", "serves": "serves"}.get(req["mode"], "door")
        for e in g["relations"]:
            if (e["type"] == typ and e["level"] != "must"
                    and {e["a"], e["b"]} == {req["a"], req["b"]}
                    and (typ != "serves" or e["a"] == req["a"])
                    and (typ == "no_door" or set(req["users"]) <= set(e["roles"]))):
                raise ToolError("level", f"{e['id']} {req['a']} {req['b']} 任务书必须项不能降级")
    for _, _, msg in contact_issues(d, brief):
        raise ToolError("contact", msg)
    try:
        return validate_graph(g), sizes
    except ValueError as exc:
        raise ToolError("graph", str(exc)) from exc


def summary(d, brief, n, *, local=False):
    groups = defaultdict(list)
    for k, group in d["groups"].items():
        groups[group].append(k)
    rooms = brief["problem"]["rooms"]
    need = needs(brief)
    roster = {}
    for group, ids in groups.items():
        roster[group] = " ".join(
            f"{k}{rooms[k]['name']}({rooms[k]['area']}㎡)" for k in sorted(ids)
        )
    touched = {k for e in d["links"].values() for k in [e["a"], e["b"]]}
    outstanding = sorted({d["groups"][k] for k in d["missing"] if k in d["groups"]})
    unstarted = sorted(k for k, ids in groups.items() if not touched.intersection(ids))
    by_start = defaultdict(list)
    for key, v in d["links"].items():
        mode = ("prefer:" if v["level"] == "prefer" else "") + v["mode"]
        by_start[v["a"]].append(f"{key}:{mode}/{v['b']}")
    return dict(
        revision=n, groups=roster, gates=d["gates"], hubs=d["hubs"], uses=d["uses"],
        transit=sorted(set(d["hubs"]) | {k for k, v in d["uses"].items() if v in {"dist", "through"}}),
        links={k: " ".join(v) for k, v in by_start.items()},
        needed={who: sorted(k for k in need if who in need[k])
                for who in ("patient", "window", "logistics", "waste")},
        staff="全部房间须从医护入口经交通或可穿行候诊到达" if not local else "全部房间需医护可达",
        unstarted=unstarted, outstanding_groups=outstanding, last_batch=d["pending"],
        changed={k: list(v) for k, v in d["changes"].items()}, repeated=d.get("repeated", []),
        total_rooms=len(rooms), total_area=sum(x["area"] for x in rooms.values()),
        lines=d["lines"], link_count=len(d["links"]),
    )
