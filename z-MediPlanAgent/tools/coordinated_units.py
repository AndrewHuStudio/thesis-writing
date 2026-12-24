"""Compile task-specific clinical interfaces before grouping generic staff support."""

from .campus_patterns import cases
from .traffic_intent import MODES
from core.tools import ToolError


def assemble(i, b, groups, staff, duties, link, hubs, allocation, waiting, access):
    p = b["problem"]
    rooms = p["rooms"]
    plan = i["coordination"]
    gates = i["gates"]
    ports = {}
    pairs = cases(p)
    by_name = {m["name"]: k for k, m in rooms.items()}

    def ids(*names):
        return [by_name[v] for v in names if v in by_name]

    def pod(stem, keys):
        allocation[stem] = keys
        ports[stem] = "_" + stem + "_0"

    def node(stem, token, title):
        hubs.append(dict(id=token, group=ports[stem], name=title, minimum=14, maximum=110, short=2.4))

    def add(k, v, mode, reason):
        access.setdefault(k, []).append((v, mode))
        link(v, k, mode, reason)

    def branch(k):
        return i["assignments"][rooms[k]["service"]]

    def care(stem, keys, wait):
        if not keys:
            return
        pod(stem, keys)
        hall = branch(keys[0])
        if wait and i["building"]["waiting"] == "distribute":
            inner = wait[0]
            waiting.add(inner)
            add(inner, hall, "patient", "科内候诊分配")
        else:
            inner = "_" + stem
            node(stem, inner, "科内分配")
            link(hall, inner, "patient", "组团接入")
        for k in keys:
            if k == inner:
                continue
            add(k, inner, "work" if k in staff else "patient", "工作人员在科内受控进入，患者权限不变")

    if any(r["kind"] == "operation" for r in pairs):
        team = ids("影像候诊", "CT机房", "CT控制", "DR机房", "摄片控制")
        care("imaging", team, ids("影像候诊"))
    if any(r["kind"] == "observe" for r in pairs):
        keys = ids("输液", "观察", "护士站", "配液")
        care("nursing", keys, [])
    if any(r["kind"] == "window" for r in pairs):
        window, wait = by_name["取药"], by_name["取药等候"]
        keys = ids("取药等候", "取药", "调剂", "药库", "药事咨询")
        pod("pharmacy", keys)
        waiting.add(wait)
        add(wait, branch(wait), "patient", "候药侧不借用工作区")
        add(window, wait, "window", "取药窗口仅供服务")
        node("pharmacy", "_prep", "药事工作通道")
        link(gates["logistics"], "_prep", "supply", "药品入库，独立于患者侧")
        for k in keys:
            if k == wait:
                continue
            if k in staff or k == window:
                add(k, "_prep", "supply" if "logistics" in duties[k] else "work", "内侧补给和操作")
            else:
                add(k, wait, "patient", "药事咨询")
    waste = ids("污物与污洗专用梯", "污洗", "污物暂存")
    if len(waste) > 1:
        pod("dirty", waste)
        node("dirty", "_collection", "污物交接")
        link(gates["waste"], "_collection", "disposal", "受控收运")
        for k in waste:
            add(k, "_collection", "disposal", "污洗、暂存与专用梯共用受控交接")
    for a in pairs:
        kind = a["kind"]
        wall = (
            kind == "operation"
            and plan["imaging"] == "paired"
            or kind == "transfer"
            and plan["pharmacy"] == "handover"
            or kind == "observe"
            and rooms[a["b"]]["name"] == plan["observe"]
        )
        if wall:
            link(a["a"], a["b"], "wall", "设计选择的邻墙，非通行许可，视线及开口待核")
    if plan["work"] == "local":
        for k, r in rooms.items():
            if k not in staff or k in access or duties[k] or not r["name"].endswith("工作"):
                continue
            if r["service"] in i["assignments"]:
                add(k, branch(k), "work", "本专科受控工作门")
                allocation["team" + k].append(k)
    return ports


def specialize(g, i, p):
    """No routine staff shortcut through waste handling for dual-use clinical stops."""
    for e in g["relations"]:
        if e["type"] == "door" and "waste" in e["roles"] and e["a"] == i["gates"]["waste"]:
            if any(f["type"] == "door" and f["b"] == e["b"] and "patient" in f["roles"] for f in g["relations"]):
                e["roles"] = ["waste"]
                e["basis"] = "双接口诊疗房沿患者侧供医护进入，污物侧仅用于收运"
    for j, pair in enumerate(cases(p)):
        a, b = pair["a"], pair["b"]
        if pair["kind"] in ("window", "waste"):
            continue
        if g["nodes"][a]["group"] != g["nodes"][b]["group"]:
            raise ToolError("team", f"{a} {b} 未落实功能单元")
        if not any({e["a"], e["b"]} == {a, b} and e["type"] == "wall" for e in g["relations"]):
            g["relations"].append(
                dict(
                    id="team/" + str(j),
                    type="near",
                    a=a,
                    b=b,
                    roles=[],
                    source="programme",
                    basis=pair["basis"],
                    level="prefer",
                    limit=i["building"]["pitch"],
                )
            )


def service_conflicts(g):
    """Mirror the necessary local patient service test in traffic_review before packing.
    Optional contacts are only possibilities. Geometry still verifies all actual openings.
    """
    from collections import defaultdict

    transit = {k for k, n in g["nodes"].items() if n.get("transit")}
    adj = defaultdict(set)
    counters = set()
    for e in g["relations"]:
        if "patient" not in e.get("roles", []):
            continue
        a, b = e["a"], e["b"]
        if e["type"] == "window":
            counters.add((a, b))
        elif e["type"] in ("door", "open"):
            adj[a].add(b)
            adj[b].add(a)
    for e in g["relations"]:
        if e["type"] != "serves" or e["level"] != "must" or "patient" not in e["roles"]:
            continue
        a, b = e["a"], e["b"]
        if (a, b) in counters or b in adj[a] or (a in transit and adj[a] & adj[b] & transit):
            continue
        yield dict(id=e["id"], room=a, target=b, shared=sorted(adj[a] & adj[b]), through=a in transit)
