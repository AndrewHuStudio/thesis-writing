"""Flag clinical conflicts without substituting guessed clinical standards for evidence."""

from collections import defaultdict
from itertools import product
import networkx as nx
from .openings import common


def index(p):
    ids = defaultdict(list)
    for key, r in p["rooms"].items():
        ids[r["activity"]].append(key)
    return ids


def interfaces(p):
    ids = index(p)
    pairs = []
    for a, b, kind, basis in [
        ("CT机房", "CT控制", "operation", "一机一控操作面，防护与净空另验"),
        ("DR机房", "摄片控制", "operation", "一机一控操作面"),
        ("护士站", "观察", "observe", "护理观察，视线需另验"),
        ("护士站", "输液", "observe", "共享照护"),
        ("护士站", "配液", "near", "工作联系"),
        ("取药等候", "取药", "window", "患者经窗口"),
        ("取药", "调剂", "transfer", "药品交接"),
        ("调剂", "药库", "stock", "药品补给"),
        ("污洗", "污物暂存", "waste", "受控收运"),
        ("污物专梯", "污洗", "waste", "专用转运"),
    ]:
        if ids[a] and ids[b]:
            for j in range(max(len(ids[a]), len(ids[b]))):
                pairs.append(
                    dict(a=ids[a][j % len(ids[a])], b=ids[b][j % len(ids[b])], kind=kind, basis=basis)
                )
    return pairs


def cases(p):
    if "commission09" in p:
        return interfaces(p)
    by_name = {r["name"]: k for k, r in p["rooms"].items()}
    out = []
    for a, b, kind, basis in [
        ("CT机房", "CT控制", "operation", "房间用途，观察及防护待核"),
        ("DR机房", "摄片控制", "operation", "房间用途，观察及防护待核"),
        ("护士站", "输液", "observe", "治疗平台与护理观察假设"),
        ("护士站", "观察", "observe", "近距离照护假设"),
        ("护士站", "配液", "near", "工作配合"),
        ("取药等候", "取药", "window", "患者只能在窗口接受服务"),
        ("取药", "调剂", "transfer", "药品交接，不赋予患者通行"),
        ("调剂", "药库", "stock", "同一药事流程"),
        ("污物与污洗专用梯", "污洗", "waste", "任务书污物专用梯"),
        ("污洗", "污物暂存", "waste", "污洗与暂存的受控联系"),
    ]:
        if a in by_name and b in by_name:
            out.append(dict(a=by_name[a], b=by_name[b], kind=kind, basis=basis))
    return out


def concerns(p, i, t):
    if t["errors"]:
        return []
    ck = t["check"]
    boxes = t["plan"]["boxes"]
    g = i["graph"]
    rooms = p["rooms"]

    def ids(activity):
        return [k for k, v in rooms.items() if v["activity"] == activity]

    public = {k for k, v in g["nodes"].items() if v["group"] == "public"}
    transit = {k for k, v in g["nodes"].items() if v.get("transit")}
    staff = nx.Graph(ck["access"]["staff"])
    notes = []
    for u in ids("采血"):
        targets = ids("标本接收")
        if not targets:
            continue
        direct = []
        rear = False
        for z in targets:
            allowed = transit | {u, z}
            if u not in staff or z not in staff:
                continue
            if nx.has_path(staff.subgraph(allowed - public), u, z):
                rear = True
                break
            if nx.has_path(staff.subgraph(allowed), u, z):
                direct.append(nx.shortest_path(staff.subgraph(allowed), u, z))
        if not rear:
            notes.append(
                dict(
                    type="标本交接",
                    entities=[u, *targets],
                    path=min(direct, key=len, default=[]),
                    advice="核对标本接收所在后场与采血所在组团。未找到避开楼层公共段的员工路径。员工通行不证明标本运输合规。",
                )
            )
    for a, z in product(ids("护士站"), ids("观察")):
        if not any(common(boxes[u], boxes[z]) for u in ids("护士站")):
            notes.append(
                dict(
                    type="观察",
                    entities=[a, z],
                    advice="未形成护士站与观察邻面。可重新分配护理操作面，视线另核。",
                )
            )
    for k, v in rooms.items():
        occupied = ck["areas"][k]
        lo, hi = v["range_m2"]
        if v["activity"] in ("药库", "调剂") and occupied < lo:
            notes.append(
                dict(
                    type="药事作业",
                    entities=[k],
                    actual=occupied,
                    planning=[lo, hi],
                    advice="优先核实作业工位与周转库存，策划区间仅作参考。",
                )
            )
        if occupied > hi and k in ck["levels"]["waste@waste"] and k in ck["levels"]["patient@main"]:
            ends = [e for e in g["relations"] if e["b"] == k and e["type"] == "door" and e["level"] == "must"]
            if len(ends) > 1:
                notes.append(
                    dict(
                        type="双侧接入",
                        entities=[k, *[e["a"] for e in ends]],
                        edges=[e["id"] for e in ends],
                        actual=occupied,
                        planning=[lo, hi],
                        advice="核实两侧主干是否迫使单室承担过长进深，考虑同科次级分配，保留污物独立接入。",
                    )
                )
    return notes
