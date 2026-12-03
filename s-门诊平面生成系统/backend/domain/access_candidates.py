"""Translate the trained access model's ordering into bounded, supported design proposals."""

from collections import Counter, defaultdict
from itertools import groupby
import re

from domain.inputs import pair_key
from domain.topology_semantics import AFFINITY, role, room_modes


# Only unambiguous functional names are mapped. An explicit unknown code is never guessed.
ALIASES = {
    "consultation": r"(?:内科|外科|全科|儿科|急诊|普通)?(?:诊室|诊察室)",
    "triage": r"(?:儿科|步入)?(?:预检)?分诊(?:服务点|点|室)?",
    "treatment": r"(?:急诊)?(?:治疗处置|处置治疗|治疗|处置|换药)室",
    "staff_support": r"医护工作室", "laboratory": r"(?:常规)?检验室",
    "nurse_station": r"护士站", "waste_handling": r"污物(?:处理)?间",
    "toilet": r"(?:公共|独立无障碍|无障碍|患者|儿童|员工|留样)?卫生间(?:组)?",
    "imaging": r"(?:DR|CT|MR|MRI)\s*检查室",
    "resuscitation": r"抢救室(?:[（(].*?[)）])?", "observation": r"留观室(?:[（(].*?[)）])?",
}


def model_inventory(rooms, vocabulary):
    names = {name: code for code, name in vocabulary["type_names"].items()}
    mapped, skipped = [], []
    for room in rooms:
        code = room.get("type")
        if not code:
            name = room.get("name", "").strip()
            code = names.get(name) or next((k for k, regex in ALIASES.items() if re.fullmatch(regex, name)), None)
        if code in vocabulary["types"] and code not in ("corridor", "unknown"):
            mapped.append(dict(id=room["id"], type=code))
        else:
            skipped.append(room["id"])
    return mapped, skipped


def rank_candidates(scores, rooms, rules, templates, brief, typed_interfaces=()):
    """Ranks are local to one inventory. Hard exclusions and evidence support precede nomination."""
    if not scores:
        return []
    room_map = {r["id"]: r for r in rooms}
    restricted = {tuple(r["pair"]) for r in rules if r["priority"] != "pending" and
                  r["relation"] in ("separate", "forbid_direct", "via_corridor")}
    explicit = {tuple(r["pair"]) for r in rules if r["priority"] != "pending" and r["relation"] == "direct"}
    required = {tuple(r["pair"]) for r in rules if r["priority"] == "hard" and r["relation"] == "direct"}
    allowed = {pair_key(*p) for p in brief["optional_connections"]} if "optional_connections" in brief else None
    case_types = {(a, b) for t in templates if t["confidence"] > 0 for a, b, kind in t["patterns"]
                  if kind == "direct"}
    interfaces = {pair_key(*i["targets"]) for rule in typed_interfaces for i in rule["items"]
                  if i["strength"] == "required" and i["kind"] in ("staff_door", "transfer_window")
                  and len(i["targets"]) == 2}
    rows = []
    pools = defaultdict(list)
    department_scope = len(rooms) > 12 and any(r.get("department") for r in rooms)
    for score in sorted(scores, key=lambda s: (-s["score"], s["pair"])):
        pair = tuple(score["pair"])
        a, b = (room_map[k] for k in pair)
        scope = "inventory"
        if department_scope:
            left, right = a.get("department"), b.get("department")
            scope = "department:" + left if left and left == right else "cross_department"
        types = pair_key(role(a), role(b))
        eligible = False
        schedule_pair = pair_key(a.get("space_id") or a["id"], b.get("space_id") or b["id"])
        if schedule_pair in interfaces:
            reason = "已交接的专用工作门或交接窗口由任务书单独实现"
        elif pair in required:
            reason = "任务书已要求直连"
        elif pair in restricted or allowed is not None and pair not in allowed:
            reason = "项目关系或许可范围排除"
        elif not set(room_modes(a)).intersection(room_modes(b)):
            reason = "无共同通行人群"
        elif pair in explicit:
            eligible, reason = True, "任务书允许直连"
        elif scope == "cross_department":
            reason = "跨部门门需要具体项目联系"
        elif types in case_types:
            eligible, reason = True, "案例直连模式"
        elif types in AFFINITY and AFFINITY[types][0] in ("near", "adjacent"):
            eligible, reason = True, AFFINITY[types][2]
        else:
            reason = "缺少空间功能联系依据"
        row = dict(score, support=reason, eligible=eligible, rank_scope=scope, nominated=False)
        rows.append(row)
        pools[scope].append(row)
    for pool in pools.values():
        nominate(pool)
    return rows


def nominate(rows):
    budget = max(1, len({rid for r in rows for rid in r["pair"]}) // 4)
    rank = 1
    raw_median = rows[len(rows)//2]["score"]
    for value, tied_rows in groupby((r for r in rows if r["eligible"]), key=lambda r: round(r["score"], 8)):
        tied = list(tied_rows)
        endpoint_counts = Counter(rid for r in tied for rid in r["pair"])
        for r in tied:
            r["rank"] = rank
            r["nominated"] = (rank + len(tied)-1 <= budget and value > round(raw_median, 8) and
                              all(endpoint_counts[rid] == 1 for rid in r["pair"]))
        rank += len(tied)
