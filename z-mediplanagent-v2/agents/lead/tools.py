import json
from typing import Annotated

from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState

from agents.knowledge import TOOLS as RESEARCH_TOOLS


@tool(response_format="content_and_artifact")
def inspect_plan(state: Annotated[dict, InjectedState]):
    """用现行房表、拓扑和场地独立重算当前候选的面积、开口、几何与入口，返回逐房复核和待核项。"""
    from services.geometry.review import inspect_project
    if not state.get("candidate"):
        return "尚无当前版本的候选，交由 Layout 求解。", None
    report = inspect_project(state)
    return json.dumps(report, ensure_ascii=False), {"review": report}


TOOLS = [*RESEARCH_TOOLS, inspect_plan]
