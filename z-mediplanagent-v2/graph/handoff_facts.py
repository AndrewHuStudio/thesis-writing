"""Index the current Analyst schedule for each role. Never infer missing routes or doors."""
from collections import Counter, defaultdict
from itertools import pairwise, zip_longest

from infrastructure.data import fingerprint
from services.documents.spatial_program import room_area_range
from services.geometry.inputs import DOORS


def _examples(rows):
    # Bound the prompt only. The original schedule and all checks still cover every item.
    return dict(总数=len(rows), 示例=rows[:8])


def _crossings(rooms, trips):
    # Show one example per actor before repeating any actor in the bounded index.
    groups = defaultdict(list)
    for trip in trips:
        for a, b in pairwise(trip["stops"]):
            if rooms[a]["department"] != rooms[b]["department"]:
                groups[trip["actor"]].append([trip["id"], trip["actor"], a, b])
    return [row for group in zip_longest(*groups.values()) for row in group if row]


def _organization(facts, role, org, rooms, points):
    facts["患者入口绑定"] = _examples([
        [e["id"], e["room"]] for e in org["entrances"]
        if e["id"] in points and points[e["id"]] != "exit"
        and "patient" in e["actors"] and "patient" in rooms[e["room"]]["access"]])
    facts["入口核对"] = "按拓扑患者权限列接驳与房间。另核普通门诊、专项转运及实际外门。"
    contacts, direct = defaultdict(set), defaultdict(set)
    for link in org["links"]:
        kind = link["kind"]
        a, b = link["a"], link["b"]
        if kind != "indirect":
            contacts[a].add(b)
            contacts[b].add(a)
        if kind in DOORS and "patient" in link["actors"]:
            direct[a].add(b)
            direct[b].add(a)
    if org.get("waiting_services"):
        rows = [[r["room"], len(r["serves"]), len(direct[r["room"]].intersection(r["serves"]))]
                for r in org["waiting_services"]]
        facts["候诊服务"] = dict(**_examples(rows), 核对="房间、服务数、其中患者直通数。可经授权门路中转。")
    if role == "layout":
        ranked = sorted(contacts, key=lambda key: -len(contacts[key]))
        facts["接面集中"] = dict(房间及邻房数=[[k, len(contacts[k])] for k in ranked[:4]],
                             核对="按门窗与共墙去重，外门另核。联查柱位、开口及可用墙长。")


def handoff_facts(state):
    """Use only published structured fields, never a draft, free-text rationale or knowledge."""
    brief = state.get("brief") or {}
    version = state["versions"].get("brief")
    rows = brief.get("rooms", [])
    if state["mode"] != "design" or not version or not rows:
        return {}
    fields = {"id", "name", "department", "min_area", "max_area", "access"}
    if not all(fields <= room.keys() for room in rows):
        return {}
    role = state["role"]
    rooms = {r["id"]: r for r in rows}
    trips = brief.get("journeys", [])
    facts = dict(房表版=version)
    if trips:
        facts["站序来源"] = "委托固定" if trips == state.get("journeys") else "Analyst"
    passages = [r for r in rows if any(word in r["name"] for word in ("走道", "通道", "走廊", "连廊"))]
    facts["按房名检索通道"] = dict(**_examples([r["id"] for r in passages]),
                              核对="仅按房名提示。区分专项和日常通行，另查兼用空间与权限。")
    if role == "analyst":
        departments = defaultdict(list)
        for row in rows:
            departments[row["department"]].append(row)
        facts["分部门净面积"] = dict(
            **_examples([[name, len(members), *room_area_range(members)]
                         for name, members in departments.items()]),
            核对="部门、室内项数、净面积上下限㎡。勿将建筑面积差额直接分给交通。")
    elif role == "topology" and trips:
        facts["跨部门站间段"] = dict(**_examples(_crossings(rooms, trips)),
                                核对="行程、使用者、连续两站。逐段落实门路，无需一律直通。")
    elif role == "layout":
        facts["通道尺度"] = _examples([[r["id"], r.get("min_side"), r["min_area"], r["max_area"]]
                                     for r in passages])
        facts["通道尺度"]["核对"] = "房间、最小短边m、净面积上下限㎡。另核连续净宽与转弯。"
    elif role == "lead":
        crossings = _crossings(rooms, trips)
        facts["跨部门站间段数"] = dict(Counter(actor for _, actor, _, _ in crossings))
        facts["窗口行程"] = _examples([j["id"] for j in trips if j.get("windows")])

    org = state.get("topology")
    points = {p["id"]: p["role"] for p in state["site"].get("entrances", [])}
    if org and state["versions"].get("topology") and org.get("brief_digest") == fingerprint(brief):
        if role != "analyst":
            facts["拓扑版"] = state["versions"]["topology"]
            _organization(facts, role, org, rooms, points)
    elif points:
        facts["接驳待核"] = dict(场地编号=list(points)[:8], 总数=len(points),
                               核对="缺同版拓扑绑定。逐处核对门诊患者到达、离院和其他接驳用途。")
    return facts
