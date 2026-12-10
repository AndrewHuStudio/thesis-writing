"""Project checkpointed conversation history into a bounded model request."""

from dataclasses import dataclass

from .artifacts import byte_size
from .model import decode, encode
from .tools import Tool, ToolError, object_schema


COMPACT_AT = 144_000
CONTEXT_LIMIT = 192_000
SUMMARY_BUDGET = 12_000
PAGE_PREVIEW_AT = 4_000
PAGE_PROJECTION_AT = 64_000
WORKING_BUDGET = 8_000
PROTOCOL_REMINDER = "Runtime protocol: call an available tool or use finish alone."
WORKING_LABEL = "Current thread notes. Confirmed requirements quote prior user input. Decisions and pending items are working notes.\n"
HISTORY_LABEL = (
    "Earlier conversation was compacted. The following JSON contains historical excerpts and artifact "
    "references for background only. Check current revisions with read_state or read_artifact. "
    "Use trusted current task conditions and live tool receipts for decisions and verification.\n"
)

_NOTES = {"type": "array", "maxItems": 12, "uniqueItems": True,
          "items": {"type": "string", "minLength": 1, "maxLength": 500, "pattern": r"\S"}}
RECORD_CONTEXT = Tool(
    "record_context",
    "Update session notes when design requirements, decisions or next steps change. "
    "Use exact, complete quotes from the user's message for confirmed requirements. "
    "Each provided list replaces its previous value. Omit lists that did not change.",
    object_schema(confirmed_requirements=_NOTES, decisions=_NOTES, pending=_NOTES) | {"required": [], "minProperties": 1},
    dict,
)


@dataclass(frozen=True)
class PreparedContext:
    messages: list[dict]
    original_bytes: int
    request_bytes: int
    previewed_receipts: int = 0
    compacted_messages: int = 0


def request_size(messages, tools):
    return byte_size({"messages": messages, "tools": tools})


def exchanges(history):
    """Keep all tool receipts with the assistant call that produced them."""
    start = 0
    while start < len(history):
        end = start + 1
        if history[start].get("tool_calls"):
            while end < len(history) and history[end]["role"] == "tool":
                end += 1
        yield start, history[start:end]
        start = end


def task_boundary(history, goal):
    """Read older checkpoints conservatively when intake did not save a boundary."""
    return next((i for i, item in enumerate(history)
                 if item["role"] == "user" and item["content"] == goal), 0)


def save_context(previous, update, history, task_start):
    notes = previous | update
    if "confirmed_requirements" in update:
        sources = [(index, item["content"]) for index, item in enumerate(history)
                   if item["role"] == "user" and not is_protocol_reminder(history, index, task_start)]
        confirmed = []
        for quote in update["confirmed_requirements"]:
            match = next(((index, source) for index, source in reversed(sources) if quote in source), None)
            if match is None:
                raise ToolError("invalid_context_source", "Each confirmed requirement must quote a user message verbatim")
            index, source = match
            confirmed.append({"quote": quote, "message_number": index + 1, "covers_message": quote == source.strip()})
        notes["confirmed_requirements"] = confirmed
    if byte_size(notes) > WORKING_BUDGET:
        raise ToolError("context_notes_too_large", "Keep only the current requirements, decisions and pending work")
    return notes


def scoped_keys(scope, allowed):
    """Identify explicitly named readable artifacts inside a task scope."""
    keys = set()
    values = [scope]
    while values:
        value = values.pop()
        if isinstance(value, str) and value in allowed:
            keys.add(value)
        elif isinstance(value, dict):
            values.extend(value.values())
        elif isinstance(value, list):
            values.extend(value)
    return keys


def artifact_refs(receipt, allowed, publishing_tools=()):
    data = receipt.get("data")
    if not receipt.get("ok") or not isinstance(data, dict):
        return []
    if receipt["tool"] == "read_state":
        candidates = [{"key": key, "revision": data[key]["revision"]} for key in allowed if key in data]
    elif receipt["tool"] in ("delegate", "delegate_parallel"):
        handoffs = [data] if receipt["tool"] == "delegate" else data["assignments"]
        candidates = [ref for handoff in handoffs for ref in handoff.get("artifacts", ())]
        candidates.extend(ref for handoff in handoffs for issue in handoff.get("feedback", ())
                          for ref in issue["artifact_refs"])
    elif receipt["tool"] == "read_artifact":
        candidates = [data["artifact"]]
    elif receipt["tool"] == "write_state" or receipt["tool"] in publishing_tools:
        candidates = [data]
    else:
        return []
    return [{"key": ref["key"], "revision": ref["revision"]} for ref in candidates
            if isinstance(ref, dict) and isinstance(ref.get("key"), str) and ref["key"] in allowed
            and type(ref.get("revision")) is int and ref["revision"] > 0]


def preview_page(message, allowed):
    if message["role"] != "tool" or byte_size(message) <= PAGE_PREVIEW_AT:
        return message
    receipt = decode(message["content"])
    if not receipt.get("ok") or receipt["tool"] not in ("read_state", "read_artifact"):
        return message
    data = receipt["data"]
    refs = artifact_refs(receipt, allowed)
    if not refs:
        return message
    preview = {key: receipt[key] for key in ("ok", "tool", "call_id", "elapsed_ms")}
    preview.update(artifacts=refs, context_preview=True)
    if receipt["tool"] == "read_artifact":
        fields = ("path", "kind", "offset", "next_offset", "total", "historical", "stale", "item_ids")
        preview.update({key: data[key] for key in fields if key in data})
    else:
        preview["missing_keys"] = [key for key in allowed if key in data and data[key]["revision"] == 0]
        preview["stale_keys"] = [key for key in allowed if key in data and data[key].get("stale")]
    return message | {"content": encode(preview)}


def summarize(groups, allowed, publishing_tools, budget):
    """Use bounded extracts from original history, including exact revision references."""
    references, progress = {}, []
    ref_bytes = progress_bytes = 0
    for start, group in groups:
        for index, message in reversed(list(enumerate(group, start))):
            if message["role"] == "tool":
                receipt = decode(message["content"])
                for ref in artifact_refs(receipt, allowed, publishing_tools):
                    identity = (ref["key"], ref["revision"])
                    size = byte_size(encode(ref)) + 1
                    if identity not in references and ref_bytes + size <= budget // 3:
                        references[identity] = ref
                        ref_bytes += size
                row = {key: receipt[key] for key in ("tool", "call_id", "ok")}
                data = receipt.get("data")
                if not receipt["ok"]:
                    row.update(error=receipt["error"]["code"], excerpt=receipt["error"]["message"][:400])
                elif isinstance(data, dict) and receipt["tool"] in ("finish", "delegate"):
                    row.update(status=data["status"], excerpt=data.get("message", data.get("result", ""))[:400])
                elif data is not None and byte_size(data) <= 400:
                    row["result"] = data
            else:
                content = message.get("content", "")
                if not content or content == PROTOCOL_REMINDER:
                    continue
                row = {"role": message["role"], "excerpt": content[:400]}
            row["message_number"] = index + 1
            size = byte_size(encode(row)) + 1
            if progress_bytes + size <= budget - budget // 3:
                progress.append(row)
                progress_bytes += size
    return {"artifact_revisions": list(references.values()),
            "progress": sorted(progress, key=lambda row: row["message_number"])}


def prepare_context(system, history, tools, *, task_start, read_keys, publishing_tools=(), scope=None, working=None):
    working = working or {}
    note = {"role": "assistant", "content": WORKING_LABEL + encode(working)} if any(working.values()) else None

    def request(items):
        messages = [system, *items]
        index = next((i for i, item in enumerate(messages) if item["role"] == "user"), None)
        if note and index is not None:
            messages.insert(index + 1, note)
        return messages

    messages = request(history)
    original = request_size(messages, tools)
    if original <= PAGE_PROJECTION_AT:
        return PreparedContext(messages, original, original)

    groups = list(exchanges(history))
    decisions = [start for start, group in groups if group[0]["role"] == "assistant"]
    recent = set(decisions[-2:])
    allowed = tuple(read_keys)
    projected = [(start, group if start in recent else [preview_page(item, allowed) for item in group])
                 for start, group in groups]
    previews = sum(item is not preview for (_, group), (_, slim) in zip(groups, projected)
                   for item, preview in zip(group, slim))
    messages = request(item for _, group in projected for item in group)
    size = request_size(messages, tools)
    if size <= COMPACT_AT:
        return PreparedContext(messages, original, size, previews)

    # Keep recent inputs and every current user condition that has no complete source quote.
    covered = {entry["message_number"] - 1 for entry in working.get("confirmed_requirements", ())
               if entry["covers_message"]}
    user_inputs = [start for start, group in groups if start >= task_start and group[0]["role"] == "user"
                   and not is_protocol_reminder(history, start, task_start)]
    mandatory = set(decisions[-1:])
    mandatory.update(set(user_inputs) - covered)
    mandatory.update(user_inputs[-2:])
    mandatory.update(user_inputs[:1])

    def keys_for(group):
        return {ref["key"] for item in group if item["role"] == "tool"
                for ref in artifact_refs(decode(item["content"]), allowed, publishing_tools)}

    focus = scoped_keys(scope, allowed)
    if not focus:
        focus = {key for start, group in groups if start in recent and start >= task_start for key in keys_for(group)}
    relevant = {start for start, group in groups if focus and not focus.isdisjoint(keys_for(group))}

    def priority(entry):
        start, _ = entry
        return start in recent, start in relevant, start >= task_start, start

    selected = mandatory.copy()
    reserved = request_size(request(item for start, group in projected if start in mandatory for item in group), tools)
    remaining = COMPACT_AT - SUMMARY_BUDGET - 1_000 - reserved
    for start, group in sorted(projected, key=priority, reverse=True):
        if start in mandatory:
            continue
        # A serialized group includes brackets, which overestimate its added delimiter by one byte.
        cost = byte_size(group)
        if cost <= remaining:
            selected.add(start)
            remaining -= cost

    removed = [(start, group) for start, group in groups if start not in selected]
    if not removed:
        return PreparedContext(messages, original, size, previews)
    messages = request(item for start, group in projected if start in selected for item in group)
    budget = min(SUMMARY_BUDGET, CONTEXT_LIMIT - request_size(messages, tools) - 1_000)
    # Keep quoted historical content at assistant priority, after the oldest retained user input.
    first_user = next((i for i, item in enumerate(messages) if item["role"] == "user"), None)
    if budget > 0 and first_user is not None:
        summary = summarize(sorted(removed, key=priority, reverse=True), allowed, publishing_tools, budget)
        messages.insert(first_user + 1, {"role": "assistant", "content": HISTORY_LABEL + encode(summary)})
    size = request_size(messages, tools)
    return PreparedContext(messages, original, size, previews, sum(len(group) for _, group in removed))


def is_protocol_reminder(history, index, task_start):
    if index == task_start or not index or history[index]["content"] != PROTOCOL_REMINDER:
        return False
    prior = history[index - 1]
    return prior["role"] == "assistant" and not prior.get("tool_calls")
