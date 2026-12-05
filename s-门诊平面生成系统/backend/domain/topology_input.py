"""Canonical, client-carried evidence for standalone and incremental topology design."""

from copy import deepcopy
from math import isfinite
from typing import TypedDict

from domain.floor_draft import fingerprint, site_areas
from domain.inputs import DesignError, boundary_from, pair_key, xy


class TopologyInput(TypedDict, total=False):
    site: dict
    brief: dict
    cases: list
    intent: str
    rules: list
    standards: list
    preferences: list
    provenance: dict


FIELDS = set(TopologyInput.__annotations__)
RELATIONS = {"direct", "forbid_direct", "adjacent", "near", "via_corridor", "separate", "unknown"}
PRIORITIES = {"hard", "soft", "pending"}
MODES = {"patient", "staff", "clean_supply", "used_supply", "stretcher"}


def rows(value, label):
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise DesignError(f"{label} 需要对象列表。")
    return value


def mapped_rooms(brief):
    rooms = rows(brief.get("rooms", []), "brief.rooms")
    result = []
    seen = set()
    for row in rooms:
        rid = row.get("id")
        if not isinstance(rid, str) or not rid.strip() or rid.startswith("@") or rid in seen:
            raise DesignError("空间 ID 必须唯一，且不能以 @ 开头。")
        seen.add(rid)
        if not all(isinstance(row.get(k, ""), str) for k in ("name", "type", "group", "department")):
            raise DesignError("空间名称、类型和组团应为文本。")
        if not (row.get("name") or row.get("type")):
            raise DesignError(f"{rid} 缺少空间名称或类型。")
        count = row.get("count", 1)
        if type(count) is not int or not 1 <= count <= 200:
            raise DesignError(f"{rid} 数量须为 1–200 的整数。")
        for key in ("min_area_m2", "max_area_m2", "target_net_m2", "capacity"):
            val = row.get(key)
            if val is not None and (type(val) not in (float, int) or not isfinite(val) or val <= 0):
                raise DesignError(f"{rid}.{key} 需要正数。")
        if (row.get("max_area_m2") or float("inf")) < (row.get("min_area_m2") or 0):
            raise DesignError(f"{rid} 面积上下限倒置。")
        if row.get("modes") is not None and (not isinstance(row["modes"], list) or not row["modes"]
                                               or any(m not in MODES for m in row["modes"])):
            raise DesignError(f"{rid} 的通行人群无效。")
        for i in range(1, count + 1):
            result.append(dict(row, id=rid if count == 1 else f"{rid}.{i}", kind="room",
                               name=row.get("name") or row["type"], space_id=row.get("space_id", rid)))
    if len({r["id"] for r in result}) != len(result) or len(result) > 400:
        raise DesignError("实例 ID 冲突或超过 400 个空间。")
    return sorted(result, key=lambda r: r["id"])


def schedule_subset(brief):
    """Keep incomplete rows in the input for repair; solve only named instances."""
    completed, questions = [], []
    for i, row in enumerate(rows(brief.get("rooms") or [], "brief.rooms"), 1):
        for key in ("name", "group", "type", "department"):
            if row.get(key) is None:
                row.pop(key, None)
        if not (row.get("name") or row.get("type")):
            if not row.get("id"):
                row["id"] = f"unnamed-{i}"
            questions.append(f"请补充空间 {row.get('id') or i} 的名称或功能类型。")
            continue
        if not row.get("id"):
            row["id"] = "room-" + fingerprint([row.get("name"), row.get("type"), row.get("department")])[:12]
        if "count" in row and row["count"] is None:
            questions.append(f"请补充空间 {row['id']} 的数量。")
            continue
        completed.append(row)
    return mapped_rooms(dict(rooms=completed)), questions


def normalize_site(site):
    out = {}
    for field in ("orientation", "source"):
        if site.get(field):
            if not isinstance(site[field], str):
                raise DesignError(f"site.{field} 需要文本。")
            out[field] = site[field]
    if site.get("available_area_m2") is not None:
        value = site["available_area_m2"]
        if type(value) not in (int, float) or not isfinite(value) or value <= 0:
            raise DesignError("可用建筑面积必须为正数。")
        out["available_area_m2"] = value
    if site.get("boundary"):
        frame = boundary_from(site)
        out.update(frame["summary"], entrance_edge=frame["entrance_edge"],
                   entrance_suggested=frame["entrance_suggested"])
    areas = site_areas(site.get("redline"), site.get("setback"))
    if areas["site_area_m2"] is not None:
        out["land_area_m2"] = areas["site_area_m2"]
    if areas["buildable_area_m2"] is not None:
        out["buildable_area_m2"] = areas["buildable_area_m2"]
    entries = rows(site.get("entries", []), "site.entries")
    if site.get("entries_pending") is True:
        out["entries_pending"] = True
    if site.get("entry_policy") == "none" and not entries:
        out["entry_policy"] = "none"
    if entries:
        if any(not isinstance(e.get("id"), str) or not e["id"] or not isinstance(e.get("name"), str)
               or not e["name"] for e in entries) or len({e["id"] for e in entries}) != len(entries):
            raise DesignError("入口需要唯一 ID 和名称。")
        for entry in entries:
            if entry.get("point_m") is not None:
                xy(entry["point_m"])
            if "modes" in entry and (not isinstance(entry["modes"], list) or not entry["modes"] or
                                     any(m not in MODES for m in entry["modes"])):
                raise DesignError("入口通行人群无效。")
        out["entries"] = entries
    return out


def merge_fields(old, delta):
    """Null explicitly clears a field. Lists replace by value; named room/rule edits use changes."""
    merged = deepcopy(old)
    for key, value in delta.items():
        if value is None:
            merged.pop(key, None)
        elif isinstance(value, dict):
            merged[key] = merge_fields(merged[key] if isinstance(merged.get(key), dict) else {}, value)
        else:
            merged[key] = deepcopy(value)
    return merged


def apply_changes(data, changes):
    for change in rows(changes, "changes"):
        field = change.get("field")
        if field not in ("rooms", "rules", "cases"):
            raise DesignError("changes.field 需要 rooms、rules 或 cases。")
        parent = data.setdefault("brief", {}) if field == "rooms" else data
        items = rows(parent.setdefault(field, []), field)
        key = change.get("id")
        if not isinstance(key, str) or not key:
            raise DesignError("增量编辑需要稳定 ID。")
        index = next((i for i, row in enumerate(items) if row.get("id") == key), None)
        if change.get("op") == "remove":
            if index is not None:
                items.pop(index)
        elif change.get("op") == "upsert" and isinstance(change.get("value"), dict):
            value = merge_fields(items[index] if index is not None else {}, change["value"]) | {"id": key}
            if index is None:
                items.append(value)
            else:
                items[index] = value
        else:
            raise DesignError("增量编辑需要 remove 或 upsert 和 value。")


def normalized(request, previous):
    if previous is not None:
        if (not isinstance(previous, dict) or previous.get("design_version") != "plan_topology.v1"
                or previous.get("checksum") != fingerprint({k: v for k, v in previous.items() if k != "checksum"})):
            raise DesignError("上一版拓扑记录或校验码无效。")
        if request.get("base_checksum", previous["checksum"]) != previous["checksum"]:
            raise DesignError("编辑基于另一版拓扑。")
    delta = {} if request.get("input") is None else request["input"]
    if not isinstance(delta, dict) or set(delta) - FIELDS:
        raise DesignError("input 包含未知字段或不是 TopologyInput 对象。")
    base = previous["input"] if previous else {}
    new_floor = "floor_draft" in request or "packet" in request and (
        (previous or {}).get("floor_packet") or {}).get("checksum") != request["packet"].get("checksum")
    if new_floor:
        # Upstream sent a complete revision. Removed rooms, boundaries and approvals must expire.
        base = {k: v for k, v in base.items() if k not in ("brief", "site", "cases", "standards")}
        if "rules" in base:
            retained = [r for r in deepcopy(base["rules"]) if r.get("origin") != "floor_study"]
            if "rules" in delta and retained:
                rebind_floor_rules(retained, previous["input"].get("brief", {}), delta.get("brief", {}))
                delta = dict(delta, rules=retained + delta["rules"])
            base["rules"] = retained
    data = merge_fields(base, delta)
    if new_floor and previous and "rules" not in delta and data.get("rules"):
        rebind_floor_rules(data["rules"], previous["input"].get("brief", {}), data.get("brief", {}))
    for key in ("site", "brief", "provenance"):
        if not isinstance(data.get(key, {}), dict):
            raise DesignError(f"{key} 需要对象。")
    for key in ("rules", "cases", "standards"):
        rows(data.get(key, []), key)
    if not isinstance(data.get("intent", ""), str):
        raise DesignError("intent 需要文本。")
    if (not isinstance(data.get("preferences", []), list)
            or any(p not in ("cluster_consultation", "separate_flows") for p in data.get("preferences", []))):
        raise DesignError("未知的组织偏好。")
    apply_changes(data, request.get("changes", []))
    return data


def rebind_floor_rules(rules, old_brief, new_brief):
    """A one-instance draft ID can acquire a .1 suffix on release. Never guess among many."""
    old, _ = schedule_subset(old_brief)
    new, _ = schedule_subset(new_brief)
    current = {r["id"] for r in new}
    aliases = {}
    for room in old:
        if room["id"] not in current:
            matches = [r["id"] for r in new if r["space_id"] == room["space_id"]]
            if len(matches) == 1 and sum(r["space_id"] == room["space_id"] for r in old) == 1:
                aliases[room["id"]] = matches[0]
    for rule in rules:
        if isinstance(rule.get("pair"), list):
            rule["pair"] = [aliases.get(rid, rid) for rid in rule["pair"]]


def constraints(data):
    brief = data.get("brief", {})
    items = []
    for field, relation, level in (("required_connections", "direct", "hard"),
                                   ("forbidden_connections", "forbid_direct", "hard"),
                                   ("optional_connections", "direct", "soft")):
        pairs = brief.get(field, [])
        if not isinstance(pairs, list):
            raise DesignError(f"{field} 需要空间对列表。")
        for pair in pairs:
            items.append(dict(pair=pair, relation=relation, priority=level, source=brief.get("source") or "任务书"))
    items.extend(deepcopy(data.get("rules", [])))
    for clause in data.get("standards", []):
        if "pair" in clause and "relation" in clause:
            items.append(dict(clause, origin="standard", source=clause.get("source") or clause.get("id"),
                              priority=clause.get("priority", "hard"),
                              verified=clause.get("verified") is True or clause.get("evidence_status") == "page_checked"))
    for item in items:
        if (not isinstance(item.get("pair"), list) or len(item["pair"]) != 2 or
                not all(isinstance(x, str) and x for x in item["pair"]) or item["pair"][0] == item["pair"][1]
                or item.get("relation") not in RELATIONS or item.get("priority") not in PRIORITIES):
            raise DesignError("关系需要两个不同的实例 ID、有效的关系及优先级。")
        item["pair"] = list(pair_key(*item["pair"]))
        if item.get("origin") == "standard" and not (item.get("verified") is True and
                                                      item.get("source") and item.get("applies_to")):
            item["priority"] = "pending"
        if not item.get("source"):
            item["source"] = "用户关系输入"
    return items
