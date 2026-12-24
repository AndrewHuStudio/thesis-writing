"""Flag clinical conflicts without substituting guessed clinical standards for evidence."""

from itertools import product
import networkx as nx
from .openings import common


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
