"""Compare the same saved requests with late and earlier artifact projection."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from core.artifacts import byte_size, read_artifact
from core.context import COMPACT_AT, prepare_context
from core.model import decode, encode
from core.repeated_calls import reject_repeat
from core.store import Store
from core.tools import ToolError
from experiments.phase09_topology import archive, read
from mediplan import load_prompt, mediplan


def check_contexts(source, runtime):
    serde = JsonPlusSerializer()
    stats = {}
    repeat_pairs = set()
    for path in sorted(source.glob("*/project.sqlite3")):
        seen = set()
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            for kind, blob in conn.execute("select type, checkpoint from checkpoints order by checkpoint_id"):
                state = serde.loads_typed((kind, blob))["channel_values"]
                if "branch:to:choose" not in state or state.get("agent") not in runtime.agents:
                    continue
                key = (state["task_id"], state["turn_id"], state["steps"])
                if key in seen:
                    continue
                seen.add(key)
                role = runtime.agents[state["agent"]]
                tools = runtime.registry(role, not state.get("parent_task_id"),
                                         read_only=bool(state.get("delegation_read_only")))
                tools = runtime.scoped_tools(state, tools)
                definitions = [tool.definition() for tool in tools.values()]
                scope = state.get("completion_scope", {})
                system = {"role": "system", "content": load_prompt(role.prompt)}
                history = state["messages"]
                repeated = historical_rejection(state, runtime.store)
                if repeated:
                    repeat_pairs.add(repeated)
                options = {"task_start": state.get("task_start", 0), "read_keys": role.read_keys,
                           "scope": scope, "working": state.get("working_context"),
                           "publishing_tools": {tool.name for tool in tools.values() if tool.publishes}}
                with patch("core.context.PAGE_PROJECTION_AT", COMPACT_AT):
                    previous = prepare_context(system, history, definitions, **options)
                optimized = prepare_context(system, history, definitions, **options)
                assert optimized.messages[0] == previous.messages[0]
                assert optimized.messages[-1] == previous.messages[-1]
                row = stats.setdefault(role.name, {"requests": 0, "smaller_requests": 0,
                                                    "late_projection_bytes": 0, "earlier_projection_bytes": 0})
                row["requests"] += 1
                row["smaller_requests"] += optimized.request_bytes < previous.request_bytes
                row["late_projection_bytes"] += previous.request_bytes
                row["earlier_projection_bytes"] += optimized.request_bytes
    return stats, len(repeat_pairs)


def historical_rejection(state, store):
    history = state["messages"]
    if len(history) < 4 or [row["role"] for row in history[-4:]] != ["assistant", "tool", "assistant", "tool"]:
        return None
    previous, rejected, latest, _ = history[-4:]
    calls = latest.get("tool_calls", [])
    receipt = decode(rejected["content"])
    if len(calls) != 1 or receipt.get("error", {}).get("code") != "invalid_issue_response":
        return None
    # The same application validator labels this historical error as requiring an argument change today.
    receipt["error"]["retry_unchanged"] = False
    checked = history[:-3] + [rejected | {"content": encode(receipt)}, latest]
    try:
        reject_repeat(store, state | {"messages": checked}, calls[0])
    except ToolError as error:
        if error.code == "repeated_tool_error":
            return previous["tool_calls"][0]["id"], calls[0]["id"]
        raise
    return None


def check_targeted_read(source):
    inputs = (
        ("county-evidence-recovered/04-finish-evidence-review", "design_brief", "requirements",
         ["professional_pediatric_pending", "professional_entry_pending", "professional_corridor_pending"]),
        ("change/03-classified-handoff", "spatial_topology", "instances", ["brief:exam:4"]),
    )
    result = []
    for case, key, path, ids in inputs:
        snapshot = read(source / case / "result.json")["state"][key]
        revision, value = snapshot["revision"], snapshot["value"]
        target = {row["id"]: row for row in value[path] if row["id"] in ids}

        def reader(keys):
            return {keys[0]: (revision, value)}

        full_bytes, pages, offset = 0, 0, 0
        while offset is not None:
            page = read_artifact(reader, key, revision, [path], offset=offset)
            full_bytes += byte_size(page)
            pages += 1
            offset = page["next_offset"]
        focused = read_artifact(reader, key, revision, [path], item_ids=ids)
        assert {item["value"]["id"]: item["value"] for item in focused["items"]} == target
        assert focused["next_offset"] is None
        result.append({"case": case, "artifact": focused["artifact"], "path": path, "ids": ids,
                       "full_pages": pages, "full_bytes": full_bytes, "targeted_bytes": byte_size(focused)})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        # Capture the normal assembly's registry without sending a model request.
        from core.runtime import Runtime
        with patch("mediplan.Runtime", wraps=Runtime) as constructor:
            mediplan(None, Store(Path(directory) / "registry.sqlite3"))
        registry = Runtime(*constructor.call_args.args, **constructor.call_args.kwargs)
        contexts, rejected_pairs = check_contexts(args.source, registry)
        report = {"context": contexts, "historical_adjacent_rejections": rejected_pairs,
                  "targeted": check_targeted_read(args.source)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    archive(args.output, report)


if __name__ == "__main__":
    main()
