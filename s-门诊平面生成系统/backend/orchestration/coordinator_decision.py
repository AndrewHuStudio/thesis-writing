"""Validate the model's action header before dispatching any operation."""

import json

from domain.inputs import DesignError
from domain.inspect_project import inspect_query
from domain.topology_coordination import TOPOLOGY_ACTIONS
from integrations.chat_stream import publish_text
from orchestration.planning_scope import FLOOR_REQUIREMENTS_ACTIONS
from orchestration.task_state import update_plan
from orchestration.human_decision import REQUEST_DECISION, decision_details


ANSWERS = {"final", "ask"}


class InvalidDecision(DesignError):
    pass


def validated_plan(plan, action):
    checked = {}
    try:
        update_plan(checked, plan)
    except DesignError as error:
        raise InvalidDecision(str(error)) from error
    if checked["scope"] == "consult" and action not in ANSWERS | {
            "inspect", "measure", "recommend_cases", "retrieve_standards", "design_research", "extract", REQUEST_DECISION}:
        raise InvalidDecision("咨询范围内只允许查阅或调研。")
    return checked


def clean_suggestions(items):
    if not isinstance(items, list):
        return []
    clean = {}
    for item in items:
        text = item.get("text") if isinstance(item, dict) else item
        if not isinstance(text, str):
            continue
        text = text.strip()
        if not text or len(text) > 64 or any(ord(ch) < 32 for ch in text):
            continue
        action = item.get("action") if isinstance(item, dict) else None
        if action in ("collect_site", "pick_boundary", "pick_site_redline", "pick_setback", "attach_brief"):
            clean[text] = {"text": text, "action": action}
        else:
            clean.setdefault(text, text)
    return list(clean.values())[:3]


def check_candidate(action, assignment, required):
    if required and action in {"generate_concept", "revise_topology"}:
        candidate = (assignment or {}).get("candidate_id")
        if candidate not in required:
            raise InvalidDecision("当前首选不能落位，必须从可执行候选中明确指定 candidate_id 和选用原因。")


def read_decision(chunks, publish, allowed, start, *, candidate_ids=()):
    header = ""
    chunks = iter(chunks)
    for chunk in chunks:
        first, separator, rest = chunk.partition("\n")
        header += first
        if len(header) > 4600:
            break
        if separator:
            parts = header.strip().split(maxsplit=1)
            action = parts[0].lower() if parts else ""
            if action not in allowed:
                break
            suggestions = []
            payload = {}
            if len(parts) > 1:
                try:
                    value = json.loads(parts[1])
                except ValueError as error:
                    if action not in ANSWERS:
                        raise InvalidDecision("动作的 JSON 说明无效。") from error
                    value = []
                if isinstance(value, dict) and "task" in value:
                    payload["task"] = validated_plan(value.pop("task"), action)
                if action == REQUEST_DECISION:
                    payload["decision"] = decision_details(value)
                elif action in ANSWERS:
                    suggestions = clean_suggestions(value.get("suggestions") if isinstance(value, dict) else value)
                elif value:
                    payload["assignment"] = assignment_for(action, value)
            elif action == REQUEST_DECISION:
                raise InvalidDecision("缺少待决问题。")
            check_candidate(action, payload.get("assignment"), candidate_ids)
            start(action)
            body = publish_text(rest.lstrip(), chunks, publish, trim_end=True)
            return {"action": action, "message": body["message"], "suggestions": suggestions, **payload}
    raise InvalidDecision("主助手返回了未开放的动作或格式不完整的回复。")


def assignment_for(action, value):
    if not isinstance(value, dict):
        raise InvalidDecision("委派说明须为对象。")
    if action in {"generate_concept", "revise_topology"} and set(value) == {"candidate_id", "reason"}:
        if all(isinstance(value[k], str) and 0 < len(value[k].strip()) <= limit
               for k, limit in (("candidate_id", 80), ("reason", 300))):
            return value
    if action == "inspect":
        try:
            return inspect_query(value)
        except DesignError as error:
            raise InvalidDecision(str(error)) from error
    if action in {"recommend_cases", "retrieve_standards", "design_research"} and value.get("refresh") is True:
        rest = {k: v for k, v in value.items() if k != "refresh"}
        return (assignment_for(action, rest) if rest else {}) | {"refresh": True}
    if action == "design_research" and set(value) == {"resume"} and value["resume"] is True:
        return value
    if action in TOPOLOGY_ACTIONS | {"recommend_cases", "retrieve_standards", "design_research"} and set(value) == {"focus"}:
        focus = value["focus"]
        if isinstance(focus, str) and 0 < len(focus.strip()) <= 300:
            return {"focus": focus.strip()}
    if action == "revise_floor" and value and not value.keys() - {"space_ids", "routes"}:
        if all(isinstance(items, list) and len(items) <= 100 and
               all(isinstance(s, str) and 0 < len(s) <= 120 for s in items) for items in value.values()):
            return value
    raise InvalidDecision("无法识别本次委派范围。")
