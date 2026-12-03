"""Read project evidence before recommending a design direction."""

import re

from agents.requirements.research_evidence import conditions, evidence_query, prior_report, retain_report
from domain.floor_draft import topics_for
from domain.inputs import DesignError
from integrations.ai import InvalidModelJSON, ask_json
from tools.floor_cases import capacity_term, recommend_cases
from tools.floor_standards import retrieve_standards
from tools.requirements_prompts import PLAN_CASE_SEARCH, READ_CASE, READ_RESEARCH_SCOPE, build_prompt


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
    values = ask_json(config, build_prompt(READ_RESEARCH_SCOPE), {"design_input": text}, structured_brief=True)
    project = {k: v for k in ("hospital_type", "location", "construction", "floor", "scale")
               if isinstance(v := values.get(k), str) and 0 < len(v) <= 40 and v in text}
    if not re.fullmatch(r"[\u4e00-\u9fff]{2,8}市?", project.get("location", "")):
        project.pop("location", None)
    topics = values.get("topics")
    return project, [t for t in ("儿科", "急诊", "抢救") if isinstance(topics, list) and t in topics and t in text]


def case_search_queries(config, state, project):
    recent = [turn["user"] for turn in state.get("history", []) if isinstance(turn.get("user"), str)][-3:]
    message = state.get("message")
    if config is None or not (message or recent):
        return ()
    try:
        result = ask_json(config, build_prompt(PLAN_CASE_SEARCH),
                          {"request": message, "recent_requests": recent, "hospital_type": project.get("hospital_type"),
                           "evidence_gap": (state.get("assignment") or {}).get("focus")}, structured_brief=True)
    except InvalidModelJSON:
        return ()  # The search tool has a public architectural query for this case.
    terms = result.get("queries")
    queries = []
    capacity = capacity_term(project)
    for term in terms if isinstance(terms, list) else ():
        if not isinstance(term, str):
            continue
        # The provider query already includes the verified project scale separately.
        if capacity:
            term = term.replace(capacity, " ")
        term = " ".join(term.split())
        if 2 <= len(term) <= 64 and term.replace(" ", "").isalpha() and term not in queries:
            queries.append(term)
            if len(queries) == 3:
                break
    return tuple(queries)


def design_research(config, state, emit):
    def start(tool):
        emit(dict(kind="stage", stage="task", status="running", tools=[tool]))

    def returned(tool, key, report):
        emit(dict(kind="stage", stage="task", status="completed", tool=tool,
                  research_context=context, **{key: report}))

    start("research_scope")
    project, topics = research_scope(config, state)
    context = conditions(project, topics)
    prior = state.get("research") or {}
    assignment = state.get("assignment") or {}
    refresh_requested = state.get("refresh_evidence") or assignment.get("refresh")
    resume = (not refresh_requested and assignment.get("resume") and prior.get("partial")
              and prior.get("context") == context)
    floor = state.get("floor")
    saved_standards = (floor or {}).get("standards") or {}
    def phase(label):
        emit(dict(kind="stage", stage="task", status="running", search_phase=label))
    def preview(case):
        emit(dict(kind="stage", stage="task", status="running", case_preview=case))
    queries = ()
    case_query = evidence_query("cases", state, context)
    standard_query = evidence_query("standards", state, context)
    cases = prior_report(state, "cases", case_query)
    reused_cases = cases is not None
    if not cases and resume and (prior.get("cases") or {}).get("options"):
        cases = prior["cases"]
    if cases is None:
        start("recommend_cases")
        queries = case_search_queries(config, state, project)
        cases = recommend_cases(project, queries=queries, progress=phase, on_case=preview)
    if not reused_cases:
        retain_report(state, "cases", cases, case_query, context)
    returned("recommend_cases", "cases", cases)
    standards = prior_report(state, "standards", standard_query)
    if standards is None:
        available = (prior.get("standards") if resume else None) or saved_standards
        if not refresh_requested and available.get("clauses") and not available.get("gaps"):
            standards = available
        else:
            start("retrieve_standards")
            standards = retrieve_standards(project, topics)
        retain_report(state, "standards", standards, standard_query, context)
    returned("retrieve_standards", "standards", standards)
    report = {k: state["research"][k] for k in ("project", "context", "cases", "standards", "evidence", "superseded")
              if k in state["research"]}
    if reused_cases and prior.get("reading"):
        report["reading"] = prior["reading"]
    elif cases["options"] and cases.get("status") != "skipped":
        start("interpret_cases")
        try:
            reading = ask_json(config, build_prompt(READ_CASE),
                               dict(project=context["project"], cases=cases, standards=standards,
                                    search_focus=queries), structured_brief=True)
            if (reading.get("case_id") not in {c["id"] for c in cases["options"]} or
                not all(isinstance(reading.get(k), str) and reading[k].strip()
                        for k in ("interpretation", "design_question"))):
                raise DesignError("案例解读缺少有效项目引用。")
            report["reading"] = {k: reading[k][:1200] for k in ("case_id", "interpretation", "design_question")}
            name = next(c["name"] for c in cases["options"] if c["id"] == reading["case_id"])
            emit(dict(kind="stage", stage="task", status="completed", tool="interpret_cases",
                      activity=f"《{name}》：{report['reading']['interpretation']} {report['reading']['design_question']}"))
        except (ValueError, RuntimeError, OSError):
            report.update(partial=True, context=context)
            report["reading_gap"] = "案例解读未完成。已保留本次案例与规范检索结果。"
            emit(dict(kind="stage", stage="task", status="failed", tool="interpret_cases",
                      activity=report["reading_gap"]))
    state["research"] = report
    result = {"status": "research_result", "research": report}
    return report, result


def research_briefing(report):
    """Carry the child's verified receipts into the generation handoff."""
    cases = report["cases"]
    options = cases["options"]
    sections = [f"本轮核对了 {len(options)} 个在线案例项目页。"]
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
