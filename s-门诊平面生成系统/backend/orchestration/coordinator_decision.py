"""Validate the model's action header before dispatching any operation."""

import json

from domain.inputs import DesignError
from domain.inspect_project import inspect_query
from domain.topology_coordination import TOPOLOGY_ACTIONS
from integrations.chat_stream import publish_text
from orchestration.human_decision import REQUEST_DECISION, decision_details


ANSWERS = {"final", "ask"}
FLOOR_REQUIREMENTS_ACTIONS = {"propose_floor", "revise_floor"}


class InvalidDecision(DesignError):
    pass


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
        if action in ("pick_boundary", "pick_site_redline", "pick_setback", "attach_brief"):
            clean[text] = {"text": text, "action": action}
        else:
            clean.setdefault(text, text)
    return list(clean.values())[:3]


def read_decision(chunks, publish, allowed, start):
    header = ""
    chunks = iter(chunks)
    for chunk in chunks:
        first, separator, rest = chunk.partition("\n")
        header += first
        if len(header) > 2400:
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
                    payload["task"] = value.pop("task")
                if action == REQUEST_DECISION:
                    payload["decision"] = decision_details(value)
                elif action in ANSWERS:
                    suggestions = clean_suggestions(value.get("suggestions") if isinstance(value, dict) else value)
                elif value:
                    payload["assignment"] = assignment_for(action, value)
            elif action == REQUEST_DECISION:
                raise InvalidDecision("缺少待决问题。")
            start(action)
            body = publish_text(rest.lstrip(), chunks,
                                (lambda _: None) if action in FLOOR_REQUIREMENTS_ACTIONS else publish,
                                trim_end=True)
            return {"action": action, "message": body["message"], "suggestions": suggestions, **payload}
    raise InvalidDecision("主助手返回了未开放的动作或格式不完整的回复。")


def assignment_for(action, value):
    if not isinstance(value, dict):
        raise InvalidDecision("委派说明须为对象。")
    if action == "inspect":
        return inspect_query(value)
    if action in {"recommend_cases", "retrieve_standards", "design_research"} and value.get("refresh") is True:
        rest = {k: v for k, v in value.items() if k != "refresh"}
        return (assignment_for(action, rest) if rest else {}) | {"refresh": True}
    if action == "design_research" and set(value) == {"resume"} and value["resume"] is True:
        return value
    if action in TOPOLOGY_ACTIONS | {"recommend_cases"} and set(value) == {"focus"}:
        focus = value["focus"]
        if isinstance(focus, str) and 0 < len(focus.strip()) <= 300:
            return {"focus": focus.strip()}
    if action == "revise_floor" and value and not value.keys() - {"space_ids", "routes"}:
        if all(isinstance(items, list) and len(items) <= 100 and
               all(isinstance(s, str) and 0 < len(s) <= 120 for s in items) for items in value.values()):
            return value
    raise InvalidDecision("无法识别本次委派范围。")
