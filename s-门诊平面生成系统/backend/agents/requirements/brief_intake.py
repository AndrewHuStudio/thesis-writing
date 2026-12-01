"""Read an uploaded project brief and, when authorized, run the requirements agent."""

from pathlib import Path

from domain.brief_boundary import extract_design_boundary
from domain.inputs import DesignError
from tools.brief_text import read_brief


def floor_upload(path, allow_api, report, *, start_tool=None, on_verified=None):
    from agents.requirements.floor_requirements import new_draft
    from domain.floor_draft import refresh
    if not isinstance(path, str) or not path.strip():
        raise DesignError("请选择本地首层设计任务书。")
    sources = {} if allow_api else None
    draft = new_draft(path, report, sources=sources)
    if allow_api:
        from agents.requirements.brief_analysis import apply_floor_analysis, interpret_upload
        if report:
            inventory = f"{len(draft['departments'])} 个部门 · {len(draft['spaces'])} 项空间"
            net = draft["area_account"].get("scheduled_net_m2")
            report(inventory + (f" · 净面积 {net:,g} m²" if isinstance(net, (int, float)) else ""))
        if start_tool:
            start_tool("interpret_brief")
        apply_floor_analysis(draft, interpret_upload(sources, draft, report, start_tool=start_tool,
                                                   on_verified=on_verified))
        refresh(draft)
    return draft


def extract_upload(request, allow_api, emit):
    path = request.get("path")
    brief = request.get("brief")
    if path is None:
        if not isinstance(brief, str) or not brief.strip() or len(brief) > 16000:
            raise DesignError("Provide task brief text with at most 16,000 characters")
    elif not isinstance(path, str) or not path.strip():
        raise DesignError("Choose a local task brief file")

    show = request.get("report_progress") is True

    def stage(status="running", **fields):
        if show:
            emit(dict(kind="stage", stage="task", status=status, **fields))

    def report(activity):
        stage(activity=activity)

    def start_tool(name):
        stage(tools=[name])

    def verified(model, findings):
        stage(model=model, verified_findings=findings)

    start_tool("read_brief" if path else "读取任务书文字")
    if path:
        if Path(path).suffix.lower() == ".docx":
            from tools.floor_brief import MissingFloorInventory, is_floor_schedule
            if is_floor_schedule(path):
                try:
                    draft = floor_upload(path, allow_api, report if show else None, start_tool=start_tool,
                                         on_verified=verified)
                except MissingFloorInventory:
                    if not allow_api:
                        raise
                    report("未识别编号空间表，继续按任务书原文解读。")
                else:
                    stage("completed", activity="首层需求草稿已生成，等待核对场地。")
                    return dict(status="floor_draft", draft=draft)
        brief = read_brief(path)
    start_tool("解析设计边界")
    result = dict(status="extracted", brief=brief, design_boundary=extract_design_boundary(brief))
    if allow_api:
        from agents.requirements.brief_analysis import interpret_upload
        sources = {f"文本行{i}": line for i, line in enumerate(brief.splitlines(), 1) if line.strip()}
        start_tool("interpret_brief")
        result["agent_analysis"] = interpret_upload(sources, report=report if show else None,
                                                    start_tool=start_tool, on_verified=verified)
    stage("completed")
    return result
