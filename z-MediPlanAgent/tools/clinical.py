"""Training-only evidence and an immutable overlay for a frozen campus brief."""

from collections import Counter, defaultdict
from functools import lru_cache
import json
from statistics import median, quantiles

from shapely import Polygon

from core.tools import ToolError
from layout_engine.validation import fingerprint
from .medigraph import DATASETS, REPO

# Domain vocabulary for functional terms missing or ambiguous in the labelled sample.
# Never infer a working door, a safety rule or a metric dimension from a label.
TERMS = {
    "候诊": "hall",
    "等候": "hall",
    "候检": "hall",
    "诊室": "consultation",
    "取药": "pharmacy_counter",
    "调剂": "pharmacy",
    "药库": "storage",
    "挂号": "registration",
    "收费": "registration",
    "机房": "imaging",
    "控制": "service_work_area",
    "工作": "staff_support",
    "处置": "treatment",
    "抢救": "resuscitation",
    "观察": "observation",
    "护士站": "nurse_station",
}
ZONE = {
    "Z01": "service",
    "Z03": "examination",
    "Z04": "treatment",
    "Z05": "pharmacy",
    "Z11": "staff_support",
    "Z12": "hospital_logistics",
    "Z13": "building_services",
    "Z14": "vertical_core",
}


@lru_cache
def reference():
    tax = json.loads((DATASETS / "taxonomy.json").read_bytes())
    train = set(json.loads((DATASETS / "splits.json").read_bytes())["partitions"]["train"])
    samples = json.loads((DATASETS / "manifest.json").read_bytes())["samples"]
    labels = defaultdict(Counter)
    kinds = {}
    for line in (DATASETS / "space_semantics.jsonl").read_bytes().splitlines():
        item = json.loads(line)
        if item["sample_id"] not in train or item["known"] != "confirmed":
            continue
        label = item["raw"]["name"]
        kinds[item["sample_id"], item["space_id"]] = item["type"]
        if label:
            labels[label][item["type"]] += 1
    ratios = defaultdict(lambda: defaultdict(list))
    for sample in samples:
        sid = sample["sample_id"]
        if (
            sid not in train
            or sample["sample_class"] != "A"
            or sample["classification_status"] != "accepted"
            or sample["floor"] != "首层"
        ):
            continue
        path = REPO / sample["files"]["annotation"]["path"]
        if not path.is_file():
            continue
        for room in json.loads(path.read_bytes())["spaces"]:
            kind = kinds.get((sid, room["id"]))
            if not kind or (kind == "consultation" and not room["name"].endswith("诊室")):
                continue
            poly = Polygon(room["polygon_px"]).minimum_rotated_rectangle
            if poly.area <= 0:
                continue
            from math import dist

            pts = list(poly.exterior.coords)
            w, d = dist(*pts[:2]), dist(*pts[1:3])
            ratios[kind][sid].append(max(w, d) / min(w, d))
    stats = {}
    for kind, groups in ratios.items():
        values = [v for g in groups.values() for v in g]
        typical = [median(g) for g in groups.values()]
        stats[kind] = dict(
            rooms=len(values),
            buildings=len(groups),
            room_median=round(median(values), 3),
            building_median=round(median(typical), 3),
            q75=(
                round(quantiles(typical, n=4, method="inclusive")[2], 3)
                if len(typical) >= 5 and len(values) >= 20
                else None
            ),
        )
    return tax, labels, stats


def classify(r):
    tax, labels, _ = reference()
    if r["kind"] in tax["space_types"] and r["kind"] != "unknown":
        return r["kind"], "brief"
    label = r["name"].rstrip("0123456789")
    if r["zone"] == "Z13":
        return "building_services", "zone"
    if r["zone"] == "Z03" and label.endswith(("CT", "磁共振")):
        return "imaging", "modality"
    for term, kind in TERMS.items():
        if label.endswith(term) and (term != "机房" or r["zone"] == "Z03"):
            return kind, "term/" + term
    for start in range(max(1, len(label) - 1)):
        freq = labels.get(label[start:])
        if freq:
            kind, n = freq.most_common(1)[0]
            if n >= sum(freq.values()) * 0.75:
                return kind, "train/" + label[start:]
    return ZONE.get(r["zone"], "unknown"), "zone"


def conditions(p, overrides, priority):
    tax, _, stats = reference()
    rooms = {}
    edits = {}
    for item in overrides:
        for k in item["rooms"]:
            if k not in p["rooms"] or k in edits or item["kind"] not in tax["space_types"]:
                raise ToolError("semantics", "Check room, type or duplicate " + k)
            edits[k] = item
    for k, r in p["rooms"].items():
        kind, source = classify(r)
        if k in edits:
            kind, source = edits[k]["kind"], "analyst/" + edits[k]["reason"]
        q = stats.get(kind, {}).get("q75")
        # Aspect preferences only. The source project still owns metric bounds and capacity.
        fallback = {"hall": 2.5, "consultation": 1.85, "imaging": 1.6}.get(kind, 2.1)
        rooms[k] = dict(
            kind=kind, source=source, aspect=q or fallback, preference="train" if q else "soft fallback"
        )
    return dict(
        project=fingerprint(p),
        version=4,
        taxonomy=tax["version"],
        priority=priority,
        rooms=rooms,
        evidence={k: v for k, v in stats.items() if k in {r["kind"] for r in rooms.values()}},
    )


def counters(profile):
    # A generic service/office label does not establish counter-based service.
    return {k for k, v in profile["rooms"].items() if v["kind"] in {"registration", "pharmacy_counter"}}


def interfaces(p, profile, links, windows):
    from layout_engine.packing import Conflict, chains
    from layout_engine.clinical_access import ROLE_SETS, policies

    rooms = profile["rooms"]
    if profile["project"] != fingerprint(p):
        raise ToolError("stale_profile", "Reconfirm derived requirements")
    invalid = [k for k in windows if k not in counters(profile)]
    if invalid or len(set(windows)) != len(windows):
        raise ToolError("window", f"核对窗口编号与重复项 {invalid}，从 counter_candidates 选择实际服务房间")
    access = policies(p, profile | dict(links=[], windows=windows))
    edges, direct, folded, seen = [], [], [], set()
    for link in links:
        a, b, mode = (link[k] for k in ("a", "b", "mode"))
        pair = frozenset((a, b))
        if len(pair) < 2 or pair in seen or not pair <= rooms.keys():
            raise ToolError("duplicate", f"检查关系 {a} {b}")
        seen.add(pair)
        if mode in ("near", "avoid"):
            continue
        if p["rooms"][a]["service"] != p["rooms"][b]["service"]:
            raise ToolError("unit", f"{a} {b} 分属不同单元，可选 near，或在同单元内组织界面")
        if mode in ROLE_SETS:
            if mode == "patient" and pair.intersection(windows):
                raise ToolError("window", f"窗口不作患者通行门 {a} {b}，请用窗口服务而非 patient")
            if mode == "patient" and any("patient" not in access[k][1] for k in pair):
                raise ToolError("permission", f"{a} {b} 涉及非公众空间，请核对工作权限")
            direct.append([a, b])
        if mode == "return":
            folded.extend([a, b])
        edges.append([a, b])
    counts = Counter(k for pair in edges for k in pair)
    if any(counts[k] > 1 for k in folded):
        raise ToolError("return", "侧廊前后组合须为独立一对，连续多房联系使用 work 或 supply")
    try:
        chains(rooms, edges)
    except Conflict as exc:
        raise ToolError("work_faces", str(exc)) from exc
    return dict(direct=direct, care=profile | dict(chains=edges, links=links, windows=windows))
