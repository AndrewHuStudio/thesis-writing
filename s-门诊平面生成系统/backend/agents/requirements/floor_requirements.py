"""Apply one requirements action and return a validated draft or topology handoff."""

import copy

from tools.floor_brief import read_floor
from tools.floor_cases import recommend_cases
from tools.floor_standards import retrieve_standards
from domain.functional_zones import imported_zone
from domain.inputs import DesignError
from domain.standard_evidence import applicability_gaps, evidence_matches, project_conditions, report_matches, site_review_items
from domain.floor_draft import (ENTRY_TOLERANCE_M, VERSION, accept_topology_input, edit_site, entry_boundary,
                               fingerprint, receive_for_topology, refresh, release_hash, review_cases, revise_space,
                               site_areas, suggest_redline, topics_for)
from .floor_entries import confirm_entries, entry_scope, site_entry_action, suggest_entries
from .site_dialogue import project_review
from .topology_review import save_choice


def site_basis(draft):
    site = draft["site"]
    redline = (site.get("redline") or {}).get("ring_m")
    setback = (site.get("setback") or {}).get("ring_m")
    return dict(site_areas(redline, setback), boundary_version=fingerprint([redline, setback]),
                target_floor_m2=(draft.get("budget") or {}).get("total_m2"))


def new_draft(path, report=None, *, sources=None):
    draft = read_floor(path, sources)
    for room in draft["spaces"]:
        room["functional_zone"] = imported_zone(room)
    if report:
        report(f"已从任务书提取 {len(draft['departments'])} 个部门、{len(draft['spaces'])} 项空间，保留了原表行号。")
    if report:
        entries = draft["site"]["entries"]
        report(f"任务书列出 {len(entries)} 个入口，位置待在建筑退线上标记。" if entries
               else "请根据首层清单和流线确认入口类型。")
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
    if action in ("suggest_entries", "confirm_entries") and request.get("site_entry_marking") is True and request.get("draft") is None:
        return site_entry_action(request)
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
        if action == "site_dialogue":
            return project_review(draft, request)
        if action == "suggest_entries":
            entry_boundary(draft["site"])
            candidates = suggest_entries(draft, request.get("history") or [])
            return dict(status="entry_suggestions", entry_suggestions=candidates, entry_tolerance_m=ENTRY_TOLERANCE_M,
                        entry_scope=entry_scope(draft))
        if action == "clear_redline":
            draft["site"].pop("pending_redline_m", None)
            old = draft["site"].get("redline") or {}
            draft["site"]["redline"] = dict(old, brief_ring_m=old.get("brief_ring_m", old.get("ring_m")),
                                           ring_m=None, adopted_from="awaiting_architect")
            draft["approvals"].pop("site", None)
        elif action in ("confirm_entries", "confirm_site"):
            confirm_entries(draft, request, review_types=action == "confirm_entries")
            if draft["site"].get("entry_policy") is None:
                draft["approvals"].pop("site", None)
            else:
                draft["approvals"]["site"] = fingerprint(draft["site"])
        elif action in ("edit_site", "suggest_redline"):
            if "entry_points" in request:
                raise DesignError("请使用「标记平面入口」确认位置。")
            prior_boundaries = site_basis(draft)["boundary_version"]
            if action == "suggest_redline":
                suggest_redline(draft)
            edit_site(draft["site"], request)
            draft["approvals"].pop("site", None)
            basis = site_basis(draft)
            if basis["boundary_version"] != prior_boundaries:
                draft["standards"].pop("choices", None)
                draft["standards"].pop("site_basis", None)
                draft["approvals"].pop("standards", None)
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
            report = retrieve_standards(draft["project"], topics_for(draft, full_catalogue=True))
            return dict(status="reference", standards=dict(report, site_basis=site_basis(draft)))
        elif action == "review_standard":
            report = copy.deepcopy(request.get("standards") or draft["standards"])
            items = site_review_items(report)
            if not items or not evidence_matches(report["clauses"], report.get("topics", []), full_catalogue=True):
                raise DesignError("本版没有可核对的场地条文。")
            basis = site_basis(draft)
            if (report.get("site_basis") or {}).get("boundary_version", basis["boundary_version"]) != basis["boundary_version"]:
                raise DesignError("退线已变更，请重新核对当前场地条件。")
            report["site_basis"] = basis
            report["site_review_items"] = items
            report["choices"] = save_choice(items, report.get("choices", {}), request)
            draft["standards"] = report
            draft["approvals"].pop("standards", None)
        elif action == "confirm_standards":
            if "standards" in request:
                draft["standards"] = copy.deepcopy(request["standards"])
            report = draft["standards"]
            topics = topics_for(draft, full_catalogue="project_conditions" in report)
            if (report["gaps"] or applicability_gaps(project_conditions(draft["project"]))
                    or not report_matches(report, topics, draft["project"])):
                raise DesignError("规范原页、版本或适用条件待核查。")
            choices = report.get("choices", {})
            if any(choices.get(row["id"]) not in {"adopt", "decline"} for row in report.get("site_review_items", [])):
                raise DesignError("请先逐条记录场地规范，复核被标记为有疑义的必需条文。")
            for row in report["clauses"]:
                if not report.get("site_review_items") or choices.get(row["id"]) == "adopt":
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
