"""One bounded LangGraph invocation per design turn; the Rhino/pipe client carries the revision."""

from functools import lru_cache
from dataclasses import dataclass
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from integrations.crew_events import crew_tool
from integrations.review_trace import graph_config

from domain.functional_zones import circulation_zone
from domain.floor_topology import candidate_routes
from domain.floor_draft import accept_topology_input, fingerprint, release_hash
from domain.access_candidates import rank_candidates
from domain.topology_coordination import received_task
from domain.inputs import DesignError, pair_key
from domain.topology_graph import SCHEMA
from domain.topology_input import apply_changes, constraints, mapped_rooms, normalize_site, normalized, schedule_subset
from domain.topology_organization import build, circulation_groups
from domain.topology_prediction import predict
from domain.topology_review import WEIGHTS, review
from domain.topology_semantics import case_patterns, initial_rooms, interpret, role, room_modes
from domain.topology_updates import evidence_state
from tools.topology_handoff import generation_handoff, single_corridor
from tools.topology_feedback import feedback_proposals
from tools.topology_sources import access_evidence, adapt_request, add_floor_requirements


SCENARIOS = {(1, 1, 1): "A", (1, 1, 0): "B", (1, 0, 1): "C", (0, 1, 1): "D",
             (1, 0, 0): "E", (0, 1, 0): "F", (0, 0, 1): "G", (0, 0, 0): "H"}


class DesignState(TypedDict, total=False):
    request: dict
    previous: dict
    packet: dict
    data: dict
    sources: dict
    disputes: list
    updates: list
    site: dict
    rooms: list
    rules: list
    patterns: list
    questions: list
    unresolved: list
    interpretation: str
    assumptions: list
    amendments: list
    scenario: str
    strategy_note: str
    predictions: list
    issues: list
    reuse: dict
    scores: list
    model: dict
    model_status: str
    alternatives: list
    network_basis: str
    result: dict


@dataclass
class TurnContext:
    api: tuple | None = None


def intake(state, runtime: Runtime[TurnContext]):
    req = adapt_request(state["request"])
    previous = state.get("previous")
    data = normalized(req, previous)
    sources, disputes, updates = evidence_state(data, req["input"], previous, req.get("resolve", {}))
    questions = [f"请确认 {d['field']} 采用原来源还是新增来源。" for d in disputes]
    unresolved = list((previous or {}).get("unresolved", []))
    interpretation = "rules"
    if req.get("dismiss_feedback") is True or req.get("changes") or req["input"].get("rules"):
        unresolved = []
    brief = data.get("brief", {})
    rooms, _ = schedule_subset(brief)
    task = received_task(req)
    text = req.get("feedback") or task.get("focus") or req.get("message")
    unscoped = bool(task and not text)
    if unscoped:
        text = task["request"]
    if not text and not rooms:
        text = brief.get("text")
    if text:
        # Edit the existing assumed program only when the user requests a room-list change.
        current = rooms or (initial_rooms() if previous and previous.get("assumptions") and "门诊" in data.get("intent", "") else [])
        edits, more = interpret(data, text, current, initial=not current, scoped=not unscoped)
        if more and current and not edits and runtime.context and runtime.context.api:
            try:
                edits = feedback_proposals(runtime.context.api, text, current)
                if edits:
                    more = []
                    interpretation = "llm_proposal"
            except (OSError, RuntimeError, ValueError) as exc:
                interpretation = f"unavailable · {exc}"
        if not rooms and current and any(e["field"] == "rooms" for e in edits):
            data.setdefault("brief", {})["rooms"] = current
        apply_changes(data, edits)
        unresolved = list(dict.fromkeys([*unresolved, *more])) if unscoped else more
    questions.extend(unresolved)
    rooms, missing_names = schedule_subset(data.get("brief", {}))
    questions.extend(missing_names)
    if not rooms and req.get("confirm_assumptions") is True and previous and previous.get("assumptions"):
        data.setdefault("brief", {})["rooms"] = [dict(r, source="用户确认初始清单") for r in initial_rooms()]
        rooms = mapped_rooms(data["brief"])
    site = normalize_site(data.get("site", {}))
    cases = case_patterns(data.get("cases", []), sources.get("cases", {}).get("confidence", .85))
    scenario = SCENARIOS[bool(set(site) - {"source"}), bool(rooms or missing_names or data.get("brief", {}).get("text")), bool(cases)]
    assumptions = []
    note = {"A": "结合建筑条件、功能清单与案例类型模式", "B": "依据场地与需求独立组织",
            "C": "提取场地与案例组织模式，等待功能清单", "D": "以案例辅助抽象拓扑",
            "E": "从场地与入口提出初步分区", "F": "按需求推理抽象空间关系",
            "G": "提取匿名类型模板，等待项目空间清单", "H": "从设计意图开始"}[scenario]
    if not rooms:
        if scenario == "H" and "门诊" in data.get("intent", ""):
            rooms = initial_rooms()
            assumptions = ["假定为基础门诊，到达后分诊、候诊、就诊。空间种类、数量和面积待建筑师确认。"]
        elif scenario == "H":
            questions.append("请说明建筑类型和本轮要组织的空间，例如门诊分诊、候诊和诊室。")
        else:
            questions.append("请提供本项目需要的空间名称和数量，以确定实际功能清单。")
    elif (previous or {}).get("assumptions") and "brief" not in req["input"] and req.get("confirm_assumptions") is not True:
        assumptions = previous["assumptions"]
    for k in ("brief", "intent", "preferences", "rules"):
        if k in data and k not in sources:
            sources[k] = dict(source="用户设计输入")
    packet = req.get("packet") or (None if "floor_draft" in req else (previous or {}).get("floor_packet"))
    amendments = []
    if packet:
        packet = accept_topology_input(packet)
        sealed = adapt_request({"packet": packet})["input"]
        if ((previous or {}).get("floor_packet") or {}).get("checksum") == packet["checksum"]:
            amendments = list(previous.get("amendments", []))
        for key in ("brief", "site"):
            if data.get(key) != sealed[key]:
                change = dict(owner="requirements", field=key, proposed=data.get(key), packet_checksum=packet["checksum"])
                if change not in amendments:
                    amendments.append(change)
                data[key] = sealed[key]
        if amendments:
            rooms = mapped_rooms(data["brief"])
            site = normalize_site(data["site"])
            questions.append("已记录对已确认首层资料的修改，请需求智能体核对后重新交接。")
    return dict(data=data, rooms=rooms, rules=constraints(data), patterns=cases, site=site,
                sources=sources, disputes=disputes, updates=updates, questions=questions,
                assumptions=assumptions, unresolved=unresolved, interpretation=interpretation,
                scenario=scenario, strategy_note=note, packet=packet, amendments=amendments)


def infer_relations(s):
    prior = s.get("previous") or {}
    enabled = s["request"].get("use_gcn", prior.get("use_gcn", True))
    if not isinstance(enabled, bool):
        raise DesignError("use_gcn 需要布尔值。")
    scores, model, status = access_evidence(s["rooms"], enabled and not s["assumptions"])
    scores = rank_candidates(scores, s["rooms"], s["rules"], s["patterns"], s["data"].get("brief", {}),
                             (s.get("packet") or {}).get("relations", []))
    preds, issues, reuse = predict(s["rooms"], s["rules"], s["patterns"], s["data"].get("preferences", []),
                                   prior.get("predictions", []), scores)
    return dict(predictions=preds, issues=issues, reuse=reuse, scores=scores, model=model, model_status=status)


def propose(s):
    brief = s["data"].get("brief", {})
    allowlist = {pair_key(*pair) for pair in brief["optional_connections"]} if "optional_connections" in brief else None
    preferences = s["data"].get("preferences", [])
    strategies = ["central"]
    modes = {mode for room in s["rooms"] for mode in room_modes(room)}
    if len(s["rooms"]) > 1 and len(modes) > 1:
        strategies.append("separated")
    groups = set(circulation_groups(s["rooms"], preferences).values())
    if len(groups) > 1 or any(r["relation"] == "separate" for r in s["rules"]) or "cluster_consultation" in preferences:
        strategies.append("grouped")
    if len(groups) > 1:
        strategies.append("axial")
    basis = fingerprint(["circulation.v2", s["rooms"], s["site"], preferences, [r["pair"] for r in s["rules"]
                        if r["priority"] == "hard" and r["relation"] == "separate"]])
    prior = s.get("previous") or {}
    networks = {c["id"]: c for c in prior.get("alternatives", [])} if basis == prior.get("network_basis") else {}
    return dict(network_basis=basis, reuse=s["reuse"] | {"reused_circulation": sorted(networks)},
                alternatives=[build(k, s["rooms"], s["site"], s["predictions"], preferences,
                                    allowlist, networks.get(k)) for k in strategies])


def reviewer(s):
    alternatives, seen = [], set()
    for candidate in s["alternatives"]:
        floor_checks = add_floor_requirements(candidate, s["packet"]) if s.get("packet") else []
        for clause in s["data"].get("standards", []):
            if "pair" not in clause or "relation" not in clause:
                floor_checks.append(dict(label=clause.get("id") or "待核对规范条款", status="pending",
                                         basis=clause.get("constraint") or clause.get("source"), owner="reviewer"))
        issues = s["issues"] + [r | {"owner": "topology"} for r in floor_checks if r["status"] == "failed"]
        if s["request"].get("generation_target") == "single_zone" and not single_corridor(candidate):
            issues = [*issues, dict(label="单区出图仅能承接单条公共走廊", status="failed",
                                    basis="单区几何生成器的交接条件", owner="generation")]
        c = review(candidate, s["rooms"], s["site"], s["rules"], s["patterns"], s["predictions"],
                   s["data"].get("brief", {}), issues)
        c["checks"].extend(r for r in floor_checks if r["status"] != "failed")
        if c["signature"] not in seen:
            alternatives.append(c)
            seen.add(c["signature"])
    alternatives.sort(key=lambda c: (not c["eligible"], -(c["score"] or 0), c["id"]))
    return dict(alternatives=alternatives)


def publish(s):
    prev = s.get("previous") or {}
    choices = [dict(candidate, nodes=[dict(n, functional_zone=zone) if (zone := circulation_zone(n)) else n
                                     for n in candidate["nodes"]]) for candidate in s.get("alternatives", [])]
    chosen = next((candidate for candidate in choices if candidate["eligible"]), None)
    status = "awaiting_review" if chosen else "blocked" if choices else "awaiting_input"
    if s["disputes"] or s["questions"]:
        status = "awaiting_input"
    if s["assumptions"] and status == "awaiting_review":
        status = "initial_assumption"
    handoff = None
    reason = "需完成输入和候选审阅。"
    if chosen and status == "awaiting_review" and not s.get("packet"):
        handoff, reason = generation_handoff(s["data"], chosen, s["rooms"], s["rules"], s["scores"], s["model"])
    elif s.get("packet"):
        reason = "整层组织待建筑师复核，现有几何生成器支持单区。"
    site = s["site"]
    zoning = []
    if site.get("entries_pending"):
        zoning.append("入口待确认")
    if site.get("entry_policy") == "none":
        zoning.append("已确认本阶段不设置入口，实际到达与疏散待后续核对。")
    elif site:
        zoning.append("围绕已知入口组织到达区" if site.get("entries") or site.get("entrance_suggested") is False
                      else "需确认到达方向，再定位公共服务区")
        if "orientation" in site:
            zoning.append(f"以{site['orientation']}为朝向参照，复核主要使用空间的采光条件")
        if site.get("span_m") and min(site["span_m"]) > 0 and max(site["span_m"])/min(site["span_m"]) >= 2:
            zoning.append("沿建筑长向比较主轴串联组织")
        if site.get("land_area_m2") and not site.get("area_m2"):
            zoning.append("按建筑退线组织试排，实际外轮廓待生成" if site.get("buildable_area_m2") else
                          "允许按用地红线先行试排，建筑退线未核实，实际外轮廓待生成")
    graph = chosen or {}
    checks = graph.get("checks", []) if chosen else [f for c in choices for f in c["checks"] if f["status"] == "failed"]
    out = dict(schema_version=SCHEMA, design_version="plan_topology.v1", scope="concept" if not s.get("packet") else "floor",
               revision=prev.get("revision", 0)+1, parent_checksum=prev.get("checksum"), status=status,
               input=s["data"], sources=s["sources"], disputes=s["disputes"], updates=s["updates"],
               scenario=s["scenario"], strategy_note=s["strategy_note"], assumptions=s["assumptions"],
               questions=s["questions"], site_analysis=site, zoning=zoning, templates=s["patterns"], constraints=s["rules"],
               unresolved=s["unresolved"], interpretation=s["interpretation"],
               amendments=s["amendments"],
               predictions=s.get("predictions", []), alternatives=choices, weights=WEIGHTS, checks=checks,
               nodes=graph.get("nodes", []), edges=graph.get("edges", []), selected=graph.get("id"),
               network_basis=s.get("network_basis"), reuse=s.get("reuse", {}),
               candidates=s.get("scores", []), model=s.get("model", {}),
               model_status=s.get("model_status", "not_run"),
               use_gcn=s["request"].get("use_gcn", prev.get("use_gcn", True)),
               advice=dict(source="rules", note=s["strategy_note"]), handoff=handoff, handoff_reason=reason)
    out["pending_spaces"] = [r for r in s["data"].get("brief", {}).get("rooms", [])
                             if "count" in r and r["count"] is None and r.get("name")]
    out["schedule_released"] = bool(s.get("packet"))
    out["room_functions"] = {r["id"]: role(r) for r in s["rooms"]}
    if not s.get("packet") and chosen and (tasks := s["data"].get("brief", {}).get("route_tasks")):
        out["routes"] = candidate_routes(tasks, chosen)
    if s["request"].get("topology_task"):
        out["topology_task"] = s["request"]["topology_task"]
    if draft := s["request"].get("floor_draft"):
        out["floor_draft_revision"] = release_hash(draft)
        out["departments"] = [{k: d[k] for k in ("id", "name")} for d in draft.get("departments", [])]
    elif prev.get("floor_draft_revision") and not s.get("packet") and not s["request"].get("input"):
        out["floor_draft_revision"] = prev["floor_draft_revision"]
        out["departments"] = prev.get("departments", [])
    if s.get("packet"):
        out["floor_packet"] = s["packet"]
        out["departments"] = [{k: d[k] for k in ("id", "name")} for d in s["packet"]["departments"]]
    return {"result": out | {"checksum": fingerprint(out)}}


@lru_cache(maxsize=1)
def design_graph():
    graph = StateGraph(DesignState, context_schema=TurnContext)
    for name, fn in (("intake", intake), ("predict", infer_relations), ("propose", propose),
                     ("review", reviewer), ("publish", publish)):
        graph.add_node(name, fn)
    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", lambda s: "predict" if s["rooms"] and not s["disputes"] else "publish",
                                ["predict", "publish"])
    graph.add_edge("predict", "propose")
    graph.add_edge("propose", "review")
    graph.add_edge("review", "publish")
    graph.add_edge("publish", END)
    return graph.compile()


def design_turn(request, emit, api=None):
    emit("topology", "running", tools=["normalize_topology_input"],
         analysis_note="我先核对当前空间清单、入口和流线条件。硬约束用于筛除冲突方案，设计偏好用于比较可选关系。")
    with crew_tool(emit, "topology", "生成并评估拓扑候选") as tool:
        with tracing_context(enabled=False):
            state = design_graph().invoke(dict(request=request, previous=request.get("previous")), graph_config(), context=TurnContext(api))
        result = state["result"]
        tool["summary"] = f"返回 {len(result['alternatives'])} 个拓扑候选"
    emit("topology", result["status"], scenario=result["scenario"], selected=result["selected"],
         candidate_count=len(result["alternatives"]),
         analysis_note=(f"已整理 {len(result['alternatives'])} 个拓扑候选。"
                        "入口和流线的空间连通关系可以先核对，实际面积与几何落位还需在平面阶段验证。"))
    return result
