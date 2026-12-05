"""Structured specialist findings carried by verified handoffs."""

from uuid import NAMESPACE_URL, uuid5
from typing import Literal, TypedDict

from .model import encode


class IssueFeedback(TypedDict):
    issue_id: str
    source_agent: str
    artifact_refs: list[dict]
    affected_entities: list[str]
    affected_count: int
    severity: Literal["blocking", "warning", "info"]
    suggested_agent: str
    status: Literal["open", "stalled"]
    evidence: dict


def issue_id(source, check, entities=()):
    return str(uuid5(NAMESPACE_URL, encode([source, check, sorted(entities)])))


def visible_feedback(completion, allowed):
    return [item for item in completion.get("feedback", ())
            if all(ref["key"] in allowed for ref in item["artifact_refs"])]
