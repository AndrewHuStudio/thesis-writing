"""Bounded requirement-agent decisions driven by tool receipts, using the existing tools."""
import re
from time import monotonic

from agents.requirements.case_fit import assessed_report, raw_pages
from agents.requirements.research_evidence import evidence_query, prior_report, retain_report
from domain.floor_draft import fingerprint
from domain.inputs import DesignError
from integrations.ai import ask_json

DECIDE = """负责建筑需求调研。在 allowed 中只选下一步，JSON 返回 action、reason（一句话说明可核对的任务依据）。
search 搜索案例；附 queries（1至3条中文建筑检索短语，只写公开建筑术语）。可根据不匹配的证据调整检索词。
assess 用原始网页评价案例。已有页面时先评价再决定是否补搜。standards 核对适用条件，具备条件才检索。
finish 表示本轮证据足够、超出可检索能力或无需调研；将可编制草稿的结论交还协调者。
若用户只查规范，省略案例。不要为了凑数量搜索；场地面积不代表床位或首层建面。不要要求用户先确定未知规模。"""


def terms(value):
    if not isinstance(value, list):
        return ()
    return tuple(dict.fromkeys(" ".join(s.split()) for s in value if isinstance(s, str)
                               and 2 <= len(s.strip()) <= 64 and s.replace(" ", "").isalnum()))[:3]


def research_loop(config, state, emit, context, search, standards_tool):
    project, topics = context["project"], context["topics"]
    prior = state.get("research") or {}
    old_cases = prior.get("cases") or state.get("case_report") or {}
    pages = raw_pages(old_cases)
    # Partial requests may have finished the web search before evaluation or provider failure.
    queries = {k: evidence_query(k, state, context) for k in ("cases", "standards")}
    cached = {k: prior_report(state, k, q, context) for k, q in queries.items()}
    refresh = state.get("refresh_evidence") or (state.get("assignment") or {}).get("refresh")
    cases = cached["cases"]
    if cases is None and not refresh:
        old_query = ((prior.get("evidence") or {}).get("cases") or {}).get("query") or {}
        if old_query.get("context") == queries["cases"]["context"]:
            cases = prior_report(state, "cases", old_query)
    standards = cached["standards"]
    message = state.get("message") or ""
    requested_standards = any(
        re.search(r"规范|条文", clause) and not re.search(r"不查|不检索|不用|无需|暂不|不要|不做|只查案例", clause)
        for clause in re.split(r"[，,。；;！!\n]", message))
    retry_cases = bool(cases and cases.get("evaluation_failures") and not refresh)
    evaluated = cases if retry_cases else None
    actions, searches = [], set()
    search_gaps = []
    search_status = "not_requested"
    deadline = monotonic() + 180
    remaining = {"search", "standards", "assess", "finish"}
    if standards:
        remaining.discard("standards")
    if cached["cases"] and not refresh:
        remaining.discard("search")
        if not retry_cases:
            remaining.discard("assess")
    if not pages:
        remaining.discard("assess")
    # Keep previously completed evidence, including when nothing needs a new lookup.
    report = dict(project=project, context=context)
    def notify(tool, status, **fields):
        emit(dict(kind="stage", stage="task", status=status, tool=tool, **fields))
    def remember(key, value, tool):
        retain_report(state, key, value, queries[key], context)
        notify(tool, "completed", research_context=context, **{key: value})

    def check_standards(entry):
        value = standards_tool(project, topics)
        entry.update(clauses=len(value["clauses"]), status=value.get("status"), gaps=value["gaps"])
        remember("standards", value, "retrieve_standards")
        return value

    failures = {}
    if cases is not None and "search" not in remaining:
        notify("recommend_cases", "completed", research_context=context, cases=cases, reused=True)
    for _ in range(6):
        allowed = set(remaining)
        if pages and (cases is None or retry_cases) and not refresh:
            allowed.discard("search")
        if searches and pages and not cases and "assess" in allowed:
            allowed.discard("finish")
        if allowed == {"finish"}:
            break
        decision_input = dict(request=message, goal=state.get("project_task"), assignment=state.get("assignment"),
                              history=[t.get("user") for t in (state.get("history") or [])[-4:]],
                              context=context, available_pages=len(pages), cases=(
                                  [{k: r.get(k) for k in ("name","applicability")} for r in cases.get("options", [])] if cases else None),
                              standards=standards, results=actions, search_gaps=search_gaps, allowed=sorted(allowed))
        tool = None
        try:
            if monotonic() >= deadline:
                raise DesignError("本轮调研已达时间上限，已保留资料。")
            decision = ask_json(config, DECIDE, decision_input, structured_brief=True)
            action = decision.get("action")
            reason = decision.get("reason")
            if action not in allowed or not isinstance(reason, str) or not reason.strip():
                raise DesignError("调研决策超出可用工具或未说明依据。")
            entry = dict(action=action, reason=reason[:300], input_version=fingerprint(decision_input))
            actions.append(entry)
            if action == "finish":
                break
            if action == "search":
                words = terms(decision.get("queries"))
                if not words or frozenset(words) in searches:
                    raise DesignError("案例搜索条件无效或与本轮已执行的搜索重复。")
            tool = {"search":"recommend_cases", "assess":"interpret_cases", "standards":"retrieve_standards"}[action]
            emit(dict(kind="stage", stage="task", status="running", tools=[tool], activity=entry["reason"]))
            if action == "search":
                searches.add(frozenset(words))
                found = search(project, queries=words, progress=lambda text: notify(tool, "running", search_phase=text),
                               on_case=lambda page: notify(tool, "running", case_preview=page))
                pages = list({r["url"]:r for r in [*pages, *raw_pages(found)]}.values())
                search_gaps = found.get("gaps", [])
                search_status = "pending" if pages else "search_failed" if found.get("status") == "search_failed" else "empty"
                entry.update(queries=words, pages=len(pages), gaps=search_gaps)
                cases = None
                refresh = False
                if pages:
                    remaining.add("assess")
                remaining.discard("search")
                notify(tool, "completed", research_context=context,
                       cases=dict(status=search_status, pages=pages, options=[], gaps=search_gaps),
                       activity=(f"已核对 {len(pages)} 个项目页，等待适用性评价。" if pages else
                                 "案例检索失败。" if search_status == "search_failed" else "未检索到项目页。"))
            elif action == "assess":
                cases = assessed_report(config, project, message, pages, search_gaps, evaluated)
                evaluated = cases
                retry_cases = False
                entry.update(offered=len(cases["options"]), rejected=len(cases["rejected"]))
                remember("cases", cases, tool)
                if issues := cases["evaluation_failures"]:
                    failures[tool] = f"{len(issues)} 个案例评价未通过，详情见案例回执。"
                remaining.discard("assess")
            else:
                standards = check_standards(entry)
                remaining.discard("standards")
        except (ValueError, RuntimeError, OSError) as exc:
            if tool == "recommend_cases":
                search_status = "search_failed"
            failures[tool or "research_scope"] = str(exc)
            notify(tool or "research_scope", "failed", activity=str(exc))
            break
    if requested_standards and standards is None and "retrieve_standards" not in failures and monotonic() < deadline:
        entry = dict(action="standards", reason="本轮明确要求核查规范。")
        actions.append(entry)
        emit(dict(kind="stage", stage="task", status="running", tools=["retrieve_standards"], activity=entry["reason"]))
        try:
            standards = check_standards(entry)
        except (ValueError, RuntimeError, OSError) as exc:
            failures["retrieve_standards"] = str(exc)
            notify("retrieve_standards", "failed", activity=str(exc))
    if cases and (issues := cases.get("evaluation_failures")):
        failures.setdefault("interpret_cases", f"{len(issues)} 个案例评价未通过，详情见案例回执。")
    if failures:
        report.update(partial=True, failures=failures)
        if gap := failures.get("interpret_cases") or failures.get("research_scope"):
            report["reading_gap"] = gap
    if pages and cases is None and (searches or report.get("partial")):
        report.update(partial=True, reading_gap=report.get("reading_gap") or "原页已保存，适用性评价待完成。")
    report.update({k:v for k,v in (state.get("research") or {}).items() if k in ("evidence","superseded","scope_input_version","standard_pages")})
    report.update(cases=cases or dict(options=[], pages=pages, gaps=search_gaps, status="pending" if pages and (searches or report.get("partial")) else search_status),
                  standards=standards or dict(clauses=[], status="not_requested", search_attempted=False,
                    gaps=["规范检索工具未返回结果。"] if "retrieve_standards" in failures else
                         ["本轮未完成规范检索。"] if requested_standards else []),
                  decisions=actions)
    state["research"] = report
    return report, dict(status="research_result", research=report)
