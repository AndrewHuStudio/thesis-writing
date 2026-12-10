"""Compact references and bounded reads of versioned JSON artifacts."""

from dataclasses import dataclass
from typing import Callable

from jsonschema import Draft202012Validator

from .completion import StateReader
from .model import encode
from .store import StaleState
from .tools import Tool, ToolError, object_schema


PAGE_BYTES = 24_000


@dataclass(frozen=True)
class Artifact:
    schema: dict
    validate: Callable[[object, StateReader], None] | None = None
    dependencies: Callable[[object], list[tuple[str, int]]] | None = None


def validate_value(key, artifact, value, read):
    issue = next(Draft202012Validator(artifact.schema).iter_errors(value), None)
    if issue:
        path = f"{key}{issue.json_path[1:]}"
        detail = issue.validator
        if issue.validator == "required":
            missing = (name for name in issue.validator_value if name not in issue.instance)
            detail = f"missing required fields: {', '.join(missing)}"
        raise ToolError("invalid_artifact", f"{path} failed schema validation ({detail})")
    if artifact.validate:
        artifact.validate(value, read)


def read_state(read, keys, reference_keys=(), *, describe=None):
    """Keep small values inline and return references for values that exceed the budget."""
    entries = (describe(keys) if describe else
               {key: (revision, value, False) for key, (revision, value) in read(keys).items()})
    result = {key: {"revision": revision, "value": None} if not revision else
              {"revision": revision, "artifact": {"key": key, "revision": revision}}
              for key, (revision, _, _) in entries.items()}
    for key, (revision, value, stale) in entries.items():
        if stale:
            result[key]["stale"] = True
        elif revision and key not in reference_keys:
            inline = result | {key: {"revision": revision, "value": value}}
            if byte_size(inline) <= PAGE_BYTES:
                result = inline
    return result


def read_tool(read, keys, *, describe=None, read_revision=None):
    schema = object_schema(key={"enum": list(keys)}, revision={"type": "integer", "minimum": 1})
    schema["properties"].update(
        path={"type": "array", "maxItems": 16, "items": {
            "anyOf": [{"type": "string", "maxLength": 256}, {"type": "integer", "minimum": 0}],
        }},
        offset={"type": "integer", "minimum": 0},
        limit={"type": "integer", "minimum": 1, "maximum": 2000},
        item_ids={"type": "array", "minItems": 1, "maxItems": 20, "uniqueItems": True,
                  "items": {"type": "string", "minLength": 1, "maxLength": 120}},
    )
    if read_revision:
        schema["properties"]["historical"] = {"type": "boolean", "description": "Read an archived snapshot for comparison."}
    return Tool("read_artifact", "Read a page by exact artifact key and revision. "
                "Use path with names or indices to select nested values. For named rows in a list such as rooms "
                "or requirements, pass item_ids to read only those IDs. Continue with next_offset.",
                schema, lambda args: read_artifact(read, **args, describe=describe, read_revision=read_revision,
                                                   allowed_sources=keys))


def byte_size(value):
    return len(encode(value).encode("utf-8"))


def select(value, path):
    for segment in path:
        if isinstance(value, dict):
            if isinstance(segment, str) and segment in value:
                value = value[segment]
                continue
            if isinstance(segment, int) and 0 <= segment < len(value):
                value = list(value.values())[segment]
                continue
        if isinstance(value, list) and isinstance(segment, int) and 0 <= segment < len(value):
            value = value[segment]
            continue
        raise ToolError("invalid_artifact_path", "Artifact path does not select a value")
    return value


def read_artifact(read, key, revision, path=None, offset=0, limit=50, *, historical=False, item_ids=None,
                  describe=None, read_revision=None, allowed_sources=None):
    revision, offset, limit = int(revision), int(offset), int(limit)
    metadata = {}
    if historical:
        snapshot = read_revision(key, revision) if read_revision else None
        if snapshot is None:
            raise ToolError("missing_revision", f"No archived snapshot of {key!r} at revision {revision}")
        value, stale, dependencies = snapshot
        if allowed_sources is not None:
            dependencies = [ref for ref in dependencies if ref["key"] in allowed_sources]
        metadata = {"historical": True, "stale": stale, "dependencies": dependencies}
    else:
        actual, value, stale = describe([key])[key] if describe else (*read([key])[key], False)
        if not actual:
            raise ToolError("missing_artifact", f"No artifact exists at {key!r}")
        if actual != revision:
            raise StaleState(key, actual, f"Artifact {key!r} revision {revision} is unavailable as a current read. "
                                          f"The current revision is {actual}. Use historical mode for comparison.")
        if stale:
            raise ToolError("stale_artifact", f"The sources of {key!r} changed; regenerate it before use")
    path = [segment if isinstance(segment, str) else int(segment) for segment in path or []]
    value = select(value, path)
    result = {"artifact": {"key": key, "revision": revision}, "path": path} | metadata
    if item_ids is not None:
        if not isinstance(value, list):
            raise ToolError("invalid_artifact_path", "item_ids requires a path to a list of records")
        selected = set(item_ids)
        rows = [(index, row) for index, row in enumerate(value)
                if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] in selected]
        missing = selected - {row["id"] for _, row in rows}
        if missing:
            raise ToolError("unknown_artifact_items", "These IDs do not occur at this version and path",
                            affected_entities=sorted(missing))
        page = read_collection([row for _, row in rows], result | {"item_ids": item_ids}, offset, limit)
        for item in page["items"]:
            item["index"] = rows[item["index"]][0]
        return page
    if isinstance(value, (dict, list)):
        return read_collection(value, result, offset, limit)
    if isinstance(value, str):
        end = min(offset + limit, len(value))
        if offset > len(value):
            raise ToolError("invalid_input", "Offset exceeds the selected text length")
        return result | {"kind": "text", "total": len(value), "offset": offset,
                         "next_offset": end if end < len(value) else None, "value": value[offset:end]}
    if offset:
        raise ToolError("invalid_input", "A scalar value does not support an offset")
    return result | {"kind": "scalar", "value": value}


def read_collection(value, result, offset, limit):
    named = isinstance(value, dict)
    entries = list(value.items()) if named else value
    total = len(entries)
    if offset > total:
        raise ToolError("invalid_input", "Offset exceeds the selected collection length")
    items = []
    page = result | {"kind": "object" if named else "array", "total": total, "offset": offset,
                     "next_offset": total, "items": items}
    available = max(0, PAGE_BYTES - byte_size(page) - 8)
    for index in range(offset, min(total, offset + limit)):
        entry = entries[index]
        item = {"index": index}
        if named:
            name, entry = entry
            if byte_size(name) <= 512:
                item["key"] = name
        item["value"] = entry
        size = byte_size(item) + 1
        if size > available:
            if items:
                break
            item.pop("value")
            item["expand"] = True
            size = byte_size(item) + 1
        items.append(item)
        available -= size
    end = offset + len(items)
    page["next_offset"] = end if end < total else None
    return page


def handoff_artifacts(evidence, actor, allowed):
    references = {}
    for item in evidence:
        ref = item.get("artifact")
        if item["agent"] == actor and ref and ref["key"] in allowed:
            references[ref["key"]] = ref
    return list(references.values())
