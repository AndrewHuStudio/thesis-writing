"""Training-only observations of public access structures. No floor coordinates leave this module."""

from collections import Counter
from functools import lru_cache
from statistics import median
from hashlib import sha256
import json
import networkx as nx
from core.workspace import ROOT
from layout_engine.site import approach_face, anchors
from .traffic_design import candidates

TYPES = {
    "hall": ("厅式", "一个到达节点直接分配多个服务组，注意入口排队和回流"),
    "lanes": ("街巷式", "公共段分支接次级通路，区分穿行与候诊"),
    "street": ("医院街式", "连续医疗街沿线分段接平台和诊区，说明各段服务"),
    "court": ("庭廊式", "院边通路联系候诊与诊疗，须明确室外空间作用"),
    "plate": ("板块式", "相邻功能板块共用边界交通，检查后场与共享资源"),
    "cluster": ("组团式", "各专业有局部分配，公共节点处理跨组返回"),
}


@lru_cache(maxsize=1)
def observations():
    root = ROOT.parent / "m-MediGraph/datasets"
    train = set(json.loads((root / "splits.json").read_bytes())["partitions"]["train"])
    rows = []
    for item in json.loads((root / "manifest.json").read_bytes())["samples"]:
        if item["sample_id"] not in train:
            continue
        record = item["files"]["annotation"]
        raw = (ROOT.parent / record["path"]).read_bytes()
        if sha256(raw).hexdigest() != record["sha256"]:
            raise ValueError("changed annotation")
        data = json.loads(raw)
        nodes = {n["id"]: n for n in data["spaces"]}
        net = nx.Graph()
        net.add_nodes_from(nodes)
        net.add_edges_from((e["source"], e["target"]) for e in data["relations"] if e["type"] == "access")
        bars = {k for k, n in nodes.items() if n["type"] in ("hall", "corridor")}
        sub = net.subgraph(bars)
        scopes = {
            k: {nodes[v]["scope"] for v in net[k] if v in nodes and v not in bars and nodes[v].get("scope")}
            for k in bars
        }
        halls = [k for k in bars if nodes[k]["type"] == "hall"]
        courtyards = [n for n in nodes.values() if n["type"] == "courtyard"]
        from shapely.geometry import Polygon

        def ring(n):
            points = n.get("polygon_px", [])
            return Polygon(points).buffer(0) if len(points) >= 3 else None

        yards = [v for v in map(ring, courtyards) if v and v.area]
        touching = 0
        if yards:
            for k in bars:
                region = ring(nodes[k])
                if region and any(region.distance(y) <= 0.06 * y.area**0.5 for y in yards):
                    touching += 1
        marks = dict(
            hall=any(len(scopes[h]) >= 3 for h in halls),
            lanes=any(sub.degree(k) >= 3 for k in bars if k not in halls),
            street=any("医疗街" in nodes[k]["name"] or "医疗主街" in nodes[k]["name"] for k in bars),
            court=touching >= 2,
            plate=any(scopes[a] and scopes[b] and scopes[a].isdisjoint(scopes[b]) for a, b in sub.edges),
            cluster=sum(1 for k in bars if len(scopes[k]) == 1 and len(set(net[k]) - bars) >= 3) >= 3,
        )
        entries = [e["target"] for e in data["relations"] if e["type"] == "entrance" and e["target"] in nodes]
        hop = min(
            (d for k in entries for j, d in nx.single_source_shortest_path_length(net, k).items() if j in halls),
            default=None,
        )
        rows.append(
            dict(
                sample=item["sample_id"],
                digest=record["sha256"],
                hall_steps=hop,
                edges=len(sub.edges),
                portals=len(entries),
                fronts=touching,
                units=len(set().union(*scopes.values())),
                marks=[k for k, v in marks.items() if v],
            )
        )
    if {r["sample"] for r in rows} != train:
        raise ValueError("incomplete training evidence")
    return rows


def patterns():
    result = {}
    for key, (name, note) in TYPES.items():
        rows = [r for r in observations() if key in r["marks"]]
        hops = [r["hall_steps"] for r in rows if r["hall_steps"] is not None]
        result[key] = dict(
            name=name,
            rule=note,
            matched=len(rows),
            train=len(observations()),
            median_public_edges=median([r["edges"] for r in rows]) if rows else None,
            median_entry_to_hall=median(hops) if hops else None,
            median_scopes=median([r["units"] for r in rows]) if rows else None,
        )
    return result


def cases(p):
    if "commission09" in p:
        from .care09 import interfaces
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


def site_brief(p):
    s = p["layout_site"]
    return dict(
        boundary=s["boundary"]["polygon"]["exterior"],
        buildable=s["buildable_areas"][0]["polygon"]["exterior"],
        approach={k: ["WSEN"[approach_face(p, k)], list(v)] for k, v in anchors(p).items()},
        interfaces=cases(p),
        peak={k: p["brief"][k] for k in ("occupants", "peak_hour", "dwell_minutes", "escorts", "lobby")},
    )


def preferences(i, b, enabled=True):
    """Identical review pool, two orderings. Rejected suggestions cannot enter the geometry objective."""
    ranked = []
    for k, record in enumerate(i["review"]):
        a, z, score = candidates(b)[record["id"]]
        if record["action"] == "reject":
            continue
        ranked.append(
            dict(id=record["id"], a=a, b=z, logit=score, source_order=k, action="prefer", reason=record["reason"])
        )
    if enabled:
        ranked.sort(key=lambda x: -x["logit"])
    for rank, e in enumerate(ranked):
        e["frontage_weight"] = 120 + 10 * (6 - rank) if enabled else 120
    return ranked[:6]
