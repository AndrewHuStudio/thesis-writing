"""Analyst owns the room schedule. A supplied room contract remains immutable."""
import json
from typing import Annotated

from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState

from agents.knowledge import TOOLS as RESEARCH_TOOLS
from infrastructure.data import Denied, require
from services import knowledge
from services.geometry.inputs import valid_windows
from services.documents.requirements import bind
from services.documents.spatial_program import room_area_range

ACTORS = {"patient", "staff", "clean", "dirty", "specimen", "medicine"}
FIELDS = {"id", "name", "department", "function", "min_area", "max_area", "min_side", "access"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _area(rooms):
    low, high = room_area_range(rooms)
    return f"{len(rooms)} 个空间，净面积合计 {low:g} 至 {high:g} m²。"


@tool(response_format="content_and_artifact")
def check_program(state: Annotated[dict, InjectedState]):
    """读取本次委托中可识别的需求、硬房表和净面积总量。未识别的条款仍须对照原文。"""
    contract = bind({"commission": state["commission"]}, 1)
    rooms = state.get("requirements") or []
    summary = _area(rooms) if rooms else "没有指定硬房表，按委托提取需求，明确说明估算依据。"
    return summary + json.dumps({"hard": contract["hard"], "unresolved_indices": contract["unresolved"],
                                "conflicts": contract.get("conflicts", []), "rooms": rooms},
                               ensure_ascii=False), None


@tool(response_format="content_and_artifact")
def search_knowledge(query: str, state: Annotated[dict, InjectedState]):
    """每次用一个简短的空间关键词检索，如“诊室”。不要拼接多个词或附加“规范”“面积”等限定。仅返回证据编号和原页定位，不能据此声称已核验条文。"""
    try:
        hits = knowledge.search(query, limit=4)
        if not hits:
            return "未命中。多个词会同时匹配，请改用一个短词，如“诊室”或“候诊”。不得虚构规范。", None
        sources = knowledge.read_many([row["id"] for row in hits])
        locators = [{k: row[k] for k in ("id", "page", "version", "scope")} for row in sources.values()]
        # No document name, original text, source file or transcription leaves the local library.
        visible = [{k: row[k] for k in ("id", "page")} for row in locators]
        return "仅供本地查证，未核条文。" + json.dumps(visible), {"evidence": locators}
    except (Denied, OSError, ValueError, KeyError, TypeError, AttributeError):
        return "检索失败，请检查查询词和本地知识库的完整性。", None


def _room_list(rows, requirements):
    fixed = {row["id"]: row for row in requirements}
    require(bool(rows) and len(fixed) == len(requirements), "房间为空或委托 ID 重复")
    rooms = {}
    for row in rows:
        require(isinstance(row, dict) and row.keys() <= FIELDS, "房间对象包含不支持的字段")
        rid = row.get("id")
        require(_text(rid) and rid not in rooms, "每个房间需独立且唯一的 id")
        if fixed:
            require(rid in fixed, f"{rid} 超出硬房表")
            for key, value in fixed[rid].items():
                require(key not in row or row[key] == value, f"{rid}.{key} 须保持委托原值 {value}")
            row = row | fixed[rid]
        for key in ("name", "department", "function"):
            require(_text(row.get(key)), f"{rid} 缺少 {key}")
        access = row.get("access")
        require(isinstance(access, list) and access and all(_text(a) and a in ACTORS for a in access)
                and len(set(access)) == len(access), f"{rid} 需合法且不重复的 access 数组")
        for key in ("min_area", "max_area", "min_side"):
            if key == "min_side" and key not in row:
                continue
            require(type(row.get(key)) in (int, float) and 0 < row[key] <= 1e100, f"{rid}.{key} 需正数")
        require(row["min_area"] <= row["max_area"], f"{rid} 面积范围颠倒")
        rooms[rid] = row
    require(fixed.keys() <= rooms.keys(), f"缺少房间 {sorted(fixed.keys() - rooms.keys())}")
    return list(rooms.values())


def _check_trips(rooms, trips):
    seen = set()
    permissions = {row["id"]: row["access"] for row in rooms}
    for trip in trips:
        require(isinstance(trip, dict) and set(trip) - {"windows"} == {"id", "actor", "stops"},
                "每条行程需 id,actor,stops，窗口办理另附 windows")
        rid, actor, stops = trip["id"], trip["actor"], trip["stops"]
        require(_text(rid) and rid not in seen and isinstance(stops, list) and len(stops) >= 2,
                "行程需唯一 id 和至少两站")
        seen.add(rid)
        for i, stop in enumerate(stops):
            require(_text(stop) and actor in permissions.get(stop, []) and (not i or stop != stops[i - 1]),
                    f"行程 {rid} 在站点 {stop} 重复、缺失或没有对应 access")
        require(valid_windows(trip, permissions),
                f"行程 {rid} 的 windows 需列不重复的 {{room,peer}}，room 在 stops 中，后台 peer 不进站。")


@tool(response_format="content_and_artifact")
def publish_brief(state: Annotated[dict, InjectedState], rooms: list[dict], rationale: str,
                  journeys: list[dict] | None = None, site_items: list[dict] | None = None):
    """提交全量房表。每项必含 id,department,function,access 字符串数组。已有硬房表按 id 原样继承
    name,min_area,max_area,min_side，否则逐房补全。rationale 说明设计依据、假设和修改。
    rooms 只放室内逐房条目，数值须为正，不能另加字段。室外和半室外要求分别放入 site_items，每项仅 id,name,requirement 三个字符串，保留面积、用途和衔接条件。
    journeys 仅提交有依据的室内行程，每项 id,actor,stops。actor 使用 access 中对应英文值，stops 只列人员进入的房间 ID。
    窗口办理可另附 windows 数组，每项 {room,peer}。room 是 stops 中实际停留的服务侧，peer 是不进入的后台。"""
    try:
        require(_text(rationale), "请说明功能划分、服务对象和修改理由")
        schedule = _room_list(rooms, state.get("requirements") or [])
        if state.get("journeys") is not None:
            require(journeys is None or journeys == state["journeys"], "须沿用委托行程序列，不要另编行程。")
            journeys = state["journeys"]
        _check_trips(schedule, journeys or [])
        brief = {"rooms": schedule, "journeys": journeys or [], "assumptions": [rationale]}
        if site_items:
            ids = {room["id"] for room in schedule}
            for item in site_items:
                require(set(item) == {"id", "name", "requirement"} and all(map(_text, item.values())),
                        "场地项只含 id、name、requirement 三个非空字符串")
                require(item["id"] not in ids, "室内外编号重复")
                ids.add(item["id"])
            brief["site_items"] = site_items
        previous = state.get("brief")
        if previous and all(previous.get(k, []) == brief.get(k, []) for k in ("rooms", "journeys", "site_items")):
            return ("房间、行程和场地项均未改变，房表未换版，原说明保留。"
                    "补充说明请写入交接，继续核对待复核的专业决定。"), None
        return f"房表已提交。室外及半室外另列 {len(site_items or [])} 项。室内" + _area(schedule) + f"已列明 {len(brief['journeys'])} 条行程。", {"brief": brief}
    except Denied as error:
        return f"房表未提交，请纠正后重新提交全部房间。{error}", None


TOOLS = [*RESEARCH_TOOLS, check_program, search_knowledge, publish_brief]
