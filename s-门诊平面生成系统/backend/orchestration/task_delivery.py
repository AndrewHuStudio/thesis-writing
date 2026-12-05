"""Reconcile the architect's commission with observable, current design artifacts."""

import re

from domain.floor_draft import fingerprint
from domain.project_facts import unapplied
from orchestration.planning_scope import advice_only_reply, delivered_floor, geometry_options, profile_answer


DELIVERABLES = {"plan", "topology", "handoff", "draft", "consult"}
MISSING = {"plan": "尚未取得本版图谱对应的平面和几何审查结果。",
           "topology": "尚未取得可审阅的当前拓扑候选。",
           "handoff": "当前首层需求尚未完成正式交接。",
           "draft": "尚未取得本轮委托的空间清单。"}


def explicit_target(text):
    if re.search(r"(?:生成|出具|交付|提供|绘制|画|设计|做|试排).{0,12}平面(?!拓扑)|出图", text) and not re.search(r"平面拓扑|平面图谱", text):
        return "plan"
    if re.search(r"正式交接|确认.{0,12}交接", text):
        return "handoff"
    if re.search(r"(?:探索|生成|交付|调整|修改|进入|开始).{0,12}(?:图谱|拓扑)", text):
        return "topology"
    if re.search(r"(?:拟|编制|编写|起草|修改|调整).{0,10}(?:清单|任务书|草稿)", text):
        return "draft"
    return None


def initial_deliverable(state, prior):
    current = state.get("message") or ""
    carried = prior.get("deliverable")
    if carried not in DELIVERABLES:
        carried = explicit_target(" ".join([prior.get("goal", ""), *[s for s in prior.get("remaining", []) if isinstance(s, str)]]))
    if state.get("design_result") or state.get("answered_decision") or state.get("resumed_from_decision") or profile_answer(state):
        return carried or explicit_target(current)
    if advice_only_reply(state):
        return "consult"
    if re.fullmatch(r"(?:请)?(?:继续|接着做|按原要求继续|继续出图|重试)[。！! ]*", current):
        return carried or explicit_target(current)
    return explicit_target(current)


def accept_task_plan(record, plan):
    # Once known, a commissioned artifact survives specialist receipts and model summaries.
    target = record.get("deliverable") or plan.get("deliverable") or explicit_target(plan["goal"])
    record.update(plan, deliverable=target or ("consult" if plan["scope"] == "consult" else None))


def artifact_ready(target, state):
    if target != "consult" and unapplied(state):
        return False
    graph = state.get("topology") or {}
    if target == "handoff":
        return delivered_floor(state)
    if target == "draft":
        return bool((state.get("floor") or {}).get("spaces") or (state.get("program") or {}).get("rooms"))
    if target == "consult":
        return True
    if not graph.get("checksum") or graph["checksum"] != fingerprint({k: v for k, v in graph.items() if k != "checksum"}):
        return False
    if target == "topology":
        return bool(graph.get("nodes") and graph.get("selected") and graph.get("status") in {"initial_assumption", "awaiting_review"})
    report = state.get("report") or {}
    chosen = (report.get("topology") or {}).get("selected_design") or {}
    scheme = state.get("selected_scheme") or report
    layout = scheme.get("layout") or {}
    review = scheme.get("evaluation") or {}
    if report.get("status") != "completed" or not (layout.get("rooms") or layout.get("available")) or not review.get("rooms"):
        return False
    if chosen.get("checksum") != graph["checksum"]:
        return False
    if report.get("design_scope") == "concept":
        verification = report.get("verification") or {}
        return bool(verification.get("geometry") is True and chosen.get("floor_revision") == graph.get("floor_draft_revision")
                    and any(c.get("eligible") and c["id"] == chosen.get("selected") for c in graph.get("alternatives", []))
                    and verification.get("candidate_id") == chosen.get("selected")
                    and (not (proof := (state.get("_task") or {}).get("generation_basis")) or
                         proof["version"] == graph["checksum"] and proof["candidate_id"] == chosen["selected"]))
    return bool(chosen.get("selected") == graph.get("selected") and state.get("confirmed_topology") == graph["checksum"])


def finish_delivery(record, state, reply):
    target = record.get("deliverable")
    action, status = reply.get("action"), reply.get("status")
    if not target:
        target = explicit_target(record.get("goal", "")) or explicit_target(" ".join(record["remaining"]))
    if not target and action in {"generate_plan", "generate_concept"}:
        target = "plan"
    proof = reply.get("execution_authorization") or {}
    if action == "generate_concept" and proof.get("candidate_id"):
        record["generation_basis"] = dict(proof)
    record["deliverable"] = target
    outcome = status
    if action == "ask" and status == "completed":
        reply["status"] = outcome = "awaiting_decision"
    elif action == "final" and status == "completed":
        if target in MISSING and not artifact_ready(target, state):
            reason = MISSING[target]
            detail = (state.get("design_result") or {}).get("detail")
            if target == "plan":
                options = geometry_options(state)
                if options and not any(row["supported"] for row in options):
                    reasons = list(dict.fromkeys(row["reason"] for row in options if row.get("reason")))
                    detail = " ".join(reasons)
                    record["capability_limits"] = options
            reply.update(status="partial", message=reason + (" " + detail if detail else ""))
            record["remaining"] = list(dict.fromkeys([reason, *record["remaining"]]))[:12]
            outcome = "limited" if record.get("capability_limits") else "partial"
        elif not target and record["remaining"]:
            outcome = "partial"
            reply.update(status="partial", message="尚有委托事项待完成。" + "、".join(record["remaining"]))
        else:
            record["remaining"] = []
            outcome = "delivered" if target in MISSING else "answered"
    record["outcome"] = outcome
