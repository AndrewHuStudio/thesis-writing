"""Retain only bounded schema paths and fixed validation categories."""

import re

from jsonschema import Draft202012Validator
from referencing import Registry

from .data import Denied

CATEGORIES = {"type": "type", "required": "required", "enum": "enum", "const": "const",
              "additionalProperties": "unknown_field", "minLength": "length", "maxLength": "length",
              "minItems": "count", "maxItems": "count", "minimum": "range", "maximum": "range",
              "exclusiveMinimum": "range", "exclusiveMaximum": "range"}
SENSITIVE = re.compile(r"secret|token|passw|credential|authorization|api_?key|private|cookie|header", re.I)


class InvalidArguments(Denied):
    def __init__(self, issues, *, rejection=None):
        super().__init__("invalid_arguments")
        self.issues = issues
        self.rejection = rejection


def safe_path(schema, instance, path):
    result = ""
    for part in path:
        if type(part) is int:
            if not isinstance(instance, list) or not 0 <= part < len(instance):
                break
            result += f"[{part}]"
            schema, instance = schema.get("items", {}), instance[part]
        else:
            fields = schema.get("properties", {})
            if (part not in fields or not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,47}", part)
                    or SENSITIVE.search(part)):
                break
            result += ("." if result else "") + part
            schema, instance = fields[part], instance.get(part)
        if len(result) > 96:
            return "$"
    return result or "$"


def validate_call(schema, args):
    issues = []
    validator = Draft202012Validator(schema, registry=Registry())
    for error in validator.iter_errors(args):
        paths = [tuple(error.absolute_path)]
        if error.validator == "required":
            paths = [(*error.absolute_path, key) for key in error.validator_value
                     if key not in error.instance]
        for path in paths:
            issue = {"path": safe_path(schema, args, path),
                     "kind": CATEGORIES.get(error.validator, "invalid")}
            if issue not in issues:
                issues.append(issue)
            if len(issues) == 8:
                raise InvalidArguments(issues)
    if issues:
        raise InvalidArguments(issues)
