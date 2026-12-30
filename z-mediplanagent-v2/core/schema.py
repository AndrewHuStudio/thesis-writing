"""Schema declarations. Core validates the model arguments before every run."""
from core.contracts import Result, Tool

TEXT = {"type": "string", "minLength": 1, "pattern": r"^\S(?:[\s\S]*\S)?$"}
NUMBER = {"type": "number", "minimum": 0}
POSITIVE = {"type": "number", "exclusiveMinimum": 0}
VERSION = {"type": "integer", "minimum": 1}
ACTOR = {"type": "string", "enum": ["patient", "staff", "clean", "dirty", "specimen", "medicine"]}


def record(*, optional=(), **fields):
    return {"type": "object", "properties": fields, "additionalProperties": False,
            "required": [key for key in fields if key not in optional]}


def array(item, minimum=1):
    return {"type": "array", "items": item, "minItems": minimum}


def checked(name, description, schema, run, *, inputs, history=(), offer_when_ready=False, required_goal=None):
    def execute(args, work):
        try:
            return run(args, work)
        except OverflowError:
            return Result({"owner": work.role, "issues": [{"path": "$", "code": "numeric_range"}]},
                          error="invalid_input")
    return Tool(name, description, schema, execute, inputs=inputs, history=history,
                offer_when_ready=offer_when_ready, required_goal=required_goal)
