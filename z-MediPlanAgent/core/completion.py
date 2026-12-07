"""Contracts and runtime evidence for task completion."""

from dataclasses import dataclass
from typing import Callable, NotRequired, TypedDict


StateReader = Callable[[list[str]], dict[str, tuple[int, object]]]


class ExecutionEvidence(TypedDict):
    tool: str
    agent: str
    call_id: str
    task_id: NotRequired[str]
    arguments: dict
    receipt: dict
    artifact: NotRequired[dict]


@dataclass(frozen=True)
class CompletionContext:
    scope: dict
    evidence: tuple[ExecutionEvidence, ...]
    read: StateReader
    published_history: Callable[[str, str, int], list[tuple[int, object]]] = lambda *_: []


@dataclass(frozen=True)
class CompletionCheck:
    reason: str | None = None
    result: dict | None = None
    message: str | None = None


@dataclass(frozen=True)
class CompletionStandard:
    description: str
    scope_schema: dict
    check: Callable[[CompletionContext], CompletionCheck]
    read_only: Callable[[dict], bool] | None = None


def check_read(context):
    keys = context.scope["keys"]
    current = context.read(keys)
    seen = set()
    for item in context.evidence:
        if not item["receipt"]["ok"]:
            continue
        data = item["receipt"]["data"]
        if item["tool"] == "read_state":
            seen.update(key for key, result in data.items()
                        if key in current and not result.get("stale") and result["revision"] == current[key][0])
        if item["tool"] == "read_artifact" and not data.get("historical"):
            key = data["artifact"]["key"]
            if key in current and data["artifact"]["revision"] == current[key][0]:
                seen.add(key)
    missing = [f"{key} (revision {current[key][0]})" for key in keys if key not in seen]
    return CompletionCheck(reason="Missing current read receipts for " + ", ".join(missing)
                           if missing else None)


CONVERSATION = CompletionStandard(
    "Answer a general question without a project deliverable.",
    {"type": "object", "additionalProperties": False},
    lambda context: CompletionCheck(),
)
READ_STATE = CompletionStandard(
    "Read the current revisions of the requested project keys.",
    {"type": "object", "properties": {"keys": {
        "type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 80},
        "minItems": 1, "maxItems": 20, "uniqueItems": True,
    }}, "required": ["keys"], "additionalProperties": False},
    check_read,
    read_only=lambda _: True,
)
