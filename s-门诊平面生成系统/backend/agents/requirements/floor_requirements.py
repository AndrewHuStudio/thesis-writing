"""Apply one requirements action and return a validated draft or topology handoff."""

import copy

from tools.floor_brief import read_floor
from tools.floor_cases import recommend_cases
from tools.floor_standards import retrieve_standards
from domain.inputs import DesignError
from domain.standard_evidence import evidence_matches
from domain.floor_draft import (VERSION, accept_topology_input, edit_site, fingerprint, receive_for_topology, refresh,
                               release_hash, review_cases, revise_space, site_issues, suggest_entries, suggest_redline, topics_for)


def new_draft(path, report=None, *, sources=None):
    draft = read_floor(path, sources)
    if report:
        report(f"已从任务书提取 {len(draft['departments'])} 个部门、{len(draft['spaces'])} 项空间，保留了原表行号。")
    suggest_entries(draft)
    if report:
        entries = draft["site"]["entries"]
        located = sum(bool(e.get("point_m")) for e in entries)
        suggested = sum(e.get("adopted_from") == "suggestion" for e in entries)
        if located and located == len(entries) and not suggested:
            report(f"已按任务书坐标定位全部 {located} 个进场点。")
        elif entries:
            report(f"已定位 {located}/{len(entries)} 个进场点，{suggested} 个建议位置需核对。")
        else:
            report("尚未定位进场点，请核对用地红线和入口资料。")
    draft.update(cases=dict(status="undecided", options=[], selected=[], gaps=[]),
                 standards=dict(clauses=[], gaps=[], status="not_requested"), approvals={})
    refresh(draft, local_routes=sources is None)
    if report:
        account = draft["area_account"]
        findings = account["issues"]
        check = f"{len(findings)} 项面积问题待核对" if findings else "面积账与任务书相符"
        area = f"{account['scheduled_net_m2']:,.5f}".rstrip("0").rstrip(".")
        report(f"已按数量和单处面积核算，清单净面积合计 {area} m²，{check}。")
    return draft


def process(request, *, case_progress=None, case_preview=None, case_queries=()):
    try:
        return dispatch(request, case_progress, case_preview, case_queries)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise DesignError("首层需求数据缺少字段或字段类型错误，请打开完整草稿或重新读取任务书。") from exc


def dispatch(request, case_progress=None, case_preview=None, case_queries=()):
    action = request.get("action", "analyze")
    if action == "receive" and "packet" in request:
        return dict(status="received", handoff=accept_topology_input(request["packet"]))
    if action == "analyze":
        path = request.get("path")
        if not isinstance(path, str) or not path.strip():
            raise DesignError("请选择本地首层设计任务书。")
        draft = new_draft(path)
    else:
        draft = copy.deepcopy(request.get("draft"))
        if not isinstance(draft, dict) or draft.get("schema_version") != VERSION:
            raise DesignError("请提供已保存的首层需求草稿。")
        refresh(draft)
        if action == "receive":
            return dict(status="received", handoff=receive_for_topology(draft))
        if action == "clear_redline":
            draft["site"].pop("pending_redline_m", None)
            old = draft["site"].get("redline") or {}
            draft["site"]["redline"] = dict(old, brief_ring_m=old.get("brief_ring_m", old.get("ring_m")),
                                           ring_m=None, adopted_from="awaiting_architect")
            draft["approvals"].pop("site", None)
        elif action in ("edit_site", "confirm_site", "suggest_redline"):
            if action == "suggest_redline":
                suggest_redline(draft)
            edit_site(draft["site"], request)
            suggest_entries(draft)
            draft["approvals"].pop("site", None)
            if action == "confirm_site":
                problems = site_issues(draft["site"])
                if problems:
                    raise DesignError(" ".join(problems))
                draft["approvals"]["site"] = fingerprint(draft["site"])
        elif action == "revise_space":
            revise_space(draft, request)
        elif action == "recommend_cases":
            cases = recommend_cases(draft["project"], request.get("urls", []), queries=case_queries,
                                    progress=case_progress, on_case=case_preview)
            return dict(status="reference", cases=cases)
        elif action == "select_cases":
            if "cases" in request:
                draft["cases"] = copy.deepcopy(request["cases"])
            review_cases(draft, request)
        elif action == "retrieve_standards":
            return dict(status="reference", standards=retrieve_standards(draft["project"], topics_for(draft)))
        elif action == "confirm_standards":
            if "standards" in request:
                draft["standards"] = copy.deepcopy(request["standards"])
            report = draft["standards"]
            if report["gaps"] or not evidence_matches(report["clauses"], topics_for(draft)):
                raise DesignError("规范原页、版本或适用条件待核查。")
            for row in report["clauses"]:
                row["review_status"] = "architect_confirmed"
            draft["approvals"]["standards"] = fingerprint(report)
        elif action == "release":
            draft["approvals"]["release"] = release_hash(draft)
            handoff = receive_for_topology(draft)
            return dict(status=draft["status"], draft=draft, handoff=handoff)
        elif action != "resume":
            raise DesignError("未知的首层需求操作。")
        if action != "resume" and draft != request["draft"]:
            draft["approvals"].pop("release", None)
        refresh(draft)
    return dict(status=draft["status"], draft=draft)
