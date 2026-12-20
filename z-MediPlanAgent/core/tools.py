"""Tool declarations and shared limits for model-visible receipts."""

from dataclasses import dataclass
from typing import Callable

from .completion import StateReader


RESULT_LIMIT = 48_000
SHORT_TEXT = {"type": "string", "minLength": 1, "maxLength": 4000, "pattern": r"\S"}
REVISION = {"type": "integer", "minimum": 0}


class ToolError(ValueError):
    def __init__(self, code, message, *, affected_entities=(), retry_unchanged=True,
                 precondition=None, input_only=False):
        super().__init__(message)
        self.code = code
        self.affected_entities = affected_entities
        self.retry_unchanged = retry_unchanged
        self.precondition = precondition
        self.input_only = input_only


def object_schema(**properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[[dict], object] | Callable[[dict, StateReader], object]
    publishes: str | None = None
    failure_dependencies: tuple[str, ...] = ()
    observation: bool = False

    def definition(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}
