"""Read project evidence before recommending a design direction."""

import re

from domain.floor_draft import refresh, topics_for
from domain.inputs import DesignError
from integrations.ai import ask_json
from tools.floor_cases import recommend_cases
from tools.floor_standards import retrieve_standards


def research_scope(config, state):
    floor = state.get("floor")
    if floor:
        return floor["project"], topics_for(floor)
    # Only the architect's messages and the brief can establish project conditions.
    text = "\n".join([state.get("brief") or ""] + [t["user"] for t in state.get("history", []) if "user" in t]
                     + [state.get("message") or ""])
    if not text.strip() or all(line.strip().rstrip("。！!") in {"生成平面", "开始生成", "直接生成", "请帮我生成门诊平面",
                      "规模还没定，先做案例和规范调研", ""} for line in text.splitlines()):
        return {}, []
    values = ask_json(config, """摘录设计者已明确给出的项目条件。每个非空值都须逐字出自原文。
返回 hospital_type、location（仅城市名）、construction、floor、scale（床位、面积或日门诊量原文）、
topics（明确纳入的儿科、急诊、抢救）。未说明、否定、仅作比较或属于参考案例的条件留空。
遇到更正以最后明确的项目要求为准，不从‘综合门诊’推断‘综合医院’。""", {"design_input": text},
                      structured_brief=True)
    project = {k: v for k in ("hospital_type", "location", "construction", "floor", "scale")
               if isinstance(v := values.get(k), str) and 0 < len(v) <= 40 and v in text}
    if not re.fullmatch(r"[\u4e00-\u9fff]{2,8}市?", project.get("location", "")):
        project.pop("location", None)
    topics = values.get("topics")
    return project, [t for t in ("儿科", "急诊", "抢救") if isinstance(topics, list) and t in topics and t in text]


def design_research(config, state, emit):
    def start(tool):
        emit(dict(kind="stage", stage="task", status="running", tools=[tool]))

    def returned(tool, key, report):
        emit(dict(kind="stage", stage="task", status="completed", tool=tool, **{key: report}))

    start("research_scope")
    try:
        project, topics = research_scope(config, state)
    except (DesignError, OSError):
        project, topics = {}, []
        emit(dict(kind="stage", stage="task", status="failed", tool="research_scope",
                  activity="未能核实项目条件，继续查找一般门诊案例。"))
    floor = state.get("floor")
    saved_cases = (floor or {}).get("cases") or {}
    saved_standards = (floor or {}).get("standards") or {}
    start("recommend_cases")
    def phase(label):
        emit(dict(kind="stage", stage="task", status="running", search_phase=label))
    if saved_cases.get("status") in {"selected", "skipped", "offered"}:
        phase("读取已有案例")
        cases = saved_cases
    else:
        cases = recommend_cases(project, progress=phase)
    returned("recommend_cases", "cases", cases)
    start("retrieve_standards")
    standards = saved_standards if saved_standards.get("clauses") and not saved_standards.get("gaps") else retrieve_standards(project, topics)
    returned("retrieve_standards", "standards", standards)
    report = dict(project={k: project[k] for k in ("hospital_type", "location", "beds", "construction", "floor", "scale")
                           if project.get(k)}, cases=cases, standards=standards)
    if cases["options"] and cases.get("status") != "skipped":
        start("interpret_cases")
        try:
            reading = ask_json(config, """从候选案例中选择一个与你收到的项目条件最相关的项目。
返回 case_id、interpretation、design_question 三个字符串。说明该条资料支持的空间组织判断，
以及需结合本项目核对的一点。分清网页所述事实和你的建议；不能声称看过平面图、
知道案例规模或符合规范，除非所给证据明确支持。""", report, structured_brief=True)
            if (reading.get("case_id") not in {c["id"] for c in cases["options"]} or
                not all(isinstance(reading.get(k), str) and reading[k].strip()
                        for k in ("interpretation", "design_question"))):
                raise DesignError("案例解读缺少有效项目引用。")
            report["reading"] = {k: reading[k][:1200] for k in ("case_id", "interpretation", "design_question")}
            name = next(c["name"] for c in cases["options"] if c["id"] == reading["case_id"])
            emit(dict(kind="stage", stage="task", status="completed", tool="interpret_cases",
                      activity=f"《{name}》：{report['reading']['interpretation']} {report['reading']['design_question']}"))
        except (ValueError, RuntimeError, OSError):
            report["reading_gap"] = "案例解读未完成。已保留本次案例与规范检索结果。"
            emit(dict(kind="stage", stage="task", status="failed", tool="interpret_cases",
                      activity=report["reading_gap"]))
    state["research"] = report
    result = {"status": "research_result", "research": report}
    if floor and (floor["cases"] != cases or floor["standards"] != standards):
        if floor["standards"] != standards:
            floor["approvals"].pop("standards", None)
        floor.update(cases=cases, standards=standards)
        floor["approvals"].pop("release", None)
        refresh(floor)
        result["draft"] = floor
    return report, result


def research_briefing(report):
    """Carry the child's verified receipts into the generation handoff."""
    cases = report["cases"]
    options = cases["options"]
    online = sum(case.get("source") == "project_page" for case in options)
    catalog = sum(case.get("source") == "reviewed_catalog" for case in options)
    sections = [f"这次找到 {len(options)} 个参考案例，其中 {online} 个核对了在线项目页，{catalog} 个来自已整理案例库。"]
    reading = report.get("reading") or {}
    case = next((item for item in options if item["id"] == reading.get("case_id")), None)
    if case:
        sections.append(f"**案例解读**　《{case['name']}》的资料提到：{case['highlight']}\n"
                        f"{reading['interpretation']}\n放到本项目，需要核对的是：{reading['design_question']}")
    elif report.get("reading_gap"):
        sections.append(report["reading_gap"])
    elif not options and cases.get("gaps"):
        sections.append(" ".join(cases["gaps"]))
    standards = report["standards"]
    clauses = standards.get("clauses") or []
    evidence = [f"{c['standard']} {c['article']}：{c['constraint']}" for c in clauses]
    evidence.extend(standards.get("gaps") or [])
    sections.append("**知识库规范**　" + ("\n".join(evidence) or "本轮尚无已核实的适用条文。"))
    return "\n\n".join(sections)
