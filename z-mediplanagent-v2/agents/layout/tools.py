"""Layout proposes contact directions. The solver determines the room geometry."""
import json
from typing import Annotated, Literal

from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState
from pydantic import BaseModel, ConfigDict

from agents.knowledge import TOOLS as RESEARCH_TOOLS
from services.geometry.precheck import repair_summary
from . import layout_engine
from .placements import contacts, resolve


class Placement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    anchor: str
    room: str
    side: Literal["x_min", "x_max", "y_min", "y_max"]


def _feedback(solution):
    status = solution["status"]
    conflict = solution["conflicts"][0]
    measurements = solution["measurements"]
    if status == "infeasible":
        proof = repair_summary(conflict)
        message = "当前条件冲突，请把证据交给责任专业复核。"
        details = proof or {"code": conflict["code"]}
    elif status == "unknown":
        message = "本次搜索未得到可复核候选，不等于无解。可调整接面方向或请 topology 评估其他组织。"
        details = dict(code=conflict["code"])
        if measurements.get("rejected"):
            details["rejected"] = measurements["rejected"]
            message += ("empty_domain 指该尺寸未产生新位置试验。按房间、失败入口各列前三，"
                        "入口所接房间可能与当时正在放入的房间不同。末次冲突仅供定位。")
        if measurements.get("frontier"):
            message += ("frontier 仅示最深分支一例，列下一房、最多两处接面最小试探长度及各前三段"
                        "已占共墙[房间,相对方向,毫米]。分支内 rejected 为空表示未记录拒绝。"
                        "unprobed 为全程未试尺寸的房数及前四例。")
    else:
        message = "输入不符合几何接口，请联系上游核对字段。"
        details = dict(code=conflict["code"])
    for key in ("minimum_area", "buildable_area", "deepest_placed", "attempts", "failed_entries",
                "empty_by_room", "last_conflict", "frontier", "unprobed"):
        if key in measurements:
            details[key] = measurements[key]
    payload = json.dumps(details, ensure_ascii=False, separators=(",", ":"))
    return f"{status} · {message} {payload}", None


@tool(response_format="content_and_artifact")
def solve(state: Annotated[dict, InjectedState], placements: list[Placement] | None = None):
    """为当前拓扑求解。placements 可省略或填 [] 自由搜索，也可用房间 ID 指定部分共墙方向。

    每项为 anchor、room、side。room 在 anchor 西、东、南、北侧分别为 x_min、x_max、y_min、y_max。
    """
    if not all(state.get(key) for key in ("site", "brief", "topology")):
        return "缺少场地、任务书或拓扑，请联系相应专业补齐。", None
    try:
        decisions = resolve(state["topology"], [p.model_dump() for p in placements]) if placements else ()
    except ValueError as error:
        return str(error), None
    except (KeyError, TypeError):
        return "invalid · 拓扑接面信息缺失，请联系 topology 补齐 links。", None
    solution = layout_engine.solve(site=state["site"], brief=state["brief"],
                                   topology=state["topology"], decisions=decisions)
    if solution["status"] != "feasible":
        return _feedback(solution)
    candidate, = solution["candidates"]
    lengths = contacts(candidate, decisions)
    if lengths is None:
        return "候选与指定接面不符，未提交候选。请调整方向或请求拓扑复核。", None
    measured = solution["measurements"]
    summary = dict(candidate_id=candidate["id"], rooms=len(measured["room_areas"]),
                   floor_area=measured["floor_area"], contact_mm=lengths,
                   pending=candidate["receipt"]["pending"])
    return json.dumps(summary, ensure_ascii=False), {"candidate": candidate}


TOOLS = [*RESEARCH_TOOLS, solve]
