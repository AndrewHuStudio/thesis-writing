"""Read-only audit of archived joint acceptance, with optional LangSmith queries."""

import argparse
import asyncio
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langsmith import Client

from core.observability import PROJECT, settings
from experiments.joint_stability_audit import independent_areas, read_stage
from tools.design_brief import brief_evidence_rows


READS = {"read_state", "read_artifact", "read_brief_draft", "read_design_brief_areas",
         "read_knowledge_evidence", "search_professional_knowledge", "search_external_cases"}
LOOKUPS = {"read_knowledge_evidence", "search_professional_knowledge", "search_external_cases"}


def signature(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def checkpoint_index(folder):
    """Only inspect trusted project databases. Deduplicate inherited checkpoint events."""
    serializer = JsonPlusSerializer()
    db = folder / "project.sqlite3"
    calls = {}
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        count = conn.execute("select count(*) from checkpoints").fetchone()[0]
        for kind, blob in conn.execute("""
            select type, checkpoint from checkpoints
            group by thread_id, checkpoint_ns having checkpoint_id = max(checkpoint_id)
        """):
            state = serializer.loads_typed((kind, blob))["channel_values"]
            for row in state.get("evidence", []):
                if identifier := row["receipt"].get("call_id"):
                    calls[identifier] = row["arguments"]
            for message in state.get("messages", []):
                for call in message.get("tool_calls", []):
                    try:
                        calls.setdefault(call["id"], json.loads(call["function"]["arguments"]))
                    except (TypeError, ValueError):
                        continue
        revisions = []
        for revision, value in conn.execute(
            "select revision, value from artifact_revisions where key = 'design_brief' order by revision"
        ):
            brief = json.loads(value)
            revisions.append({"revision": revision, "area": independent_areas(brief),
                              "evidence": sum(len(row.get("knowledge_evidence", []))
                                              for row in brief_evidence_rows(brief))})
    return calls, {"checkpoints": count, "formal_briefs": revisions}


def stage_metrics(path, calls):
    result, tools = read_stage(path)
    log = (path / "events.jsonl").read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in log if line.startswith('{"kind"')]
    seen, seen_args, failed = set(), set(), set()
    last_model = {}
    by_agent = {}
    for event in events:
        if "agent" not in event:
            continue
        agent = event["agent"]
        row = by_agent.setdefault(agent, {"usage": Counter(), "counts": Counter(),
                                          "errors": Counter(), "tool_bytes": Counter(),
                                          "tool_calls": Counter(), "repeat_read_arguments": Counter(),
                                          "tokens_before_error": Counter(),
                                          "repeat_reads": Counter(), "largest_receipts": {},
                                          "input_sequence": [], "context_bytes": []})
        kind = event["kind"]
        task = (event["task_id"], event.get("turn_id"))
        row["counts"][kind] += 1
        if kind == "model_finished":
            usage = event.get("usage") or {}
            row["usage"].update(usage)
            last_model[task] = usage.get("total_tokens", 0)
            if "input_tokens" in usage:
                row["input_sequence"].append(usage["input_tokens"])
        elif kind == "context_prepared":
            row["context_bytes"].append([event["context_original_bytes"], event["context_bytes"]])
        elif kind == "tool_result":
            receipt = event["receipt"]
            preceding_tokens = last_model.pop(task, 0)
            name = receipt["tool"]
            data = receipt.get("data")
            size = len(json.dumps(receipt, ensure_ascii=False, separators=(",", ":")).encode())
            row["tool_calls"][name] += 1
            row["tool_bytes"][name] += size
            row["largest_receipts"][name] = max(row["largest_receipts"].get(name, 0), size)
            if name == "delegate" and receipt["ok"]:
                row["counts"]["delegate_status:" + data["status"]] += 1
                row["counts"]["delegate_without_artifact:" + data["status"]] += not data.get("artifacts")
            error = receipt.get("error", {}).get("code")
            if name in LOOKUPS and isinstance(data, dict) and data.get("status") in {
                "error", "unavailable", "not_found", "no_match", "stale_reference"
            }:
                error = data.get("reason") or data["status"]
            if error:
                row["errors"][f"{name}:{error}"] += 1
                row["tokens_before_error"][f"{name}:{error}"] += preceding_tokens
            args = calls.get(receipt["call_id"])
            if args is not None:
                row["counts"]["checkpoint_call_matched"] += 1
                key = (agent, name, signature(args))
                if error:
                    failed_key = (*key, error)
                    row["counts"]["identical_failed_retries"] += failed_key in failed
                    failed.add(failed_key)
                if name in READS:
                    row["repeat_read_arguments"][name] += key in seen_args
                    seen_args.add(key)
            if name in READS and receipt["ok"] and not error:
                key = (agent, name, signature(data))
                row["repeat_reads"][name] += key in seen
                seen.add(key)
    cli = result["cli"] or {}
    return {"stage": f"{path.parent.name}/{path.name}", "cli_status": cli.get("status"),
            "stop_reason": cli.get("stop_reason"), "task_id": result["task_id"],
            "wall_seconds": result["elapsed"], "tools": len(tools), "trace_url": cli.get("trace_url"),
            "agents": by_agent}


async def verify_cloud(stages):
    config = settings()
    client = Client(api_key=config["LANGSMITH_API_KEY"], api_url=config.get("LANGSMITH_ENDPOINT"),
                    workspace_id=config.get("LANGSMITH_WORKSPACE_ID"), timeout_ms=25_000)
    project = str(client.read_project(project_name=PROJECT).id)
    limit = asyncio.Semaphore(4)

    async def verify(stage):
        url = stage["trace_url"]
        if not url:
            return
        trace_id = urlsplit(url).path.split("/trace/", 1)[1].split("/")[0]
        async with limit:
            spans = (await client.traces.list_runs(trace_id, project_id=project, selects=[
                "ID", "NAME", "RUN_TYPE", "PARENT_RUN_IDS", "METADATA", "TRACE_ID",
                "START_TIME", "END_TIME", "INPUTS", "OUTPUTS",
            ])).items
        index = {str(span.id): span for span in spans}
        model_usage, model_seconds, error_codes, context_bytes = {}, Counter(), Counter(), {}
        for span in spans:
            metadata = span.metadata or {}
            role = metadata.get("agent", "unknown")
            if span.run_type == "llm":
                usage = (span.outputs or {}).get("usage_metadata") or {}
                model_usage.setdefault(role, Counter()).update({key: value for key, value in usage.items()
                                                                 if type(value) is int})
                if "context_bytes" in metadata:
                    context_bytes.setdefault(role, []).append([metadata["context_original_bytes"], metadata["context_bytes"]])
                if span.start_time and span.end_time:
                    model_seconds[role] += round((span.end_time - span.start_time).total_seconds(), 3)
            if code := metadata.get("error_code"):
                error_codes[f"{role}/{span.name}/{code}"] += 1
        stage["cloud"] = {"spans": len(index), "usage": model_usage, "model_seconds": model_seconds,
                          "errors": error_codes, "context_bytes": context_bytes,
                          "task_matches": index[trace_id].metadata["task_id"] == stage["task_id"],
                          "parent_links_intact": all(str(span.trace_id) == trace_id and
                              (str(span.id) == trace_id or span.parent_run_ids and
                               str(span.parent_run_ids[0]) == trace_id and
                               all(str(parent) in index for parent in span.parent_run_ids)) for span in spans),
                          "payloads_hidden": all(not span.inputs and
                              not (set(span.outputs or {}) - {"usage_metadata"}) for span in spans)}

    results = await asyncio.gather(*(verify(stage) for stage in stages), return_exceptions=True)
    for stage, result in zip(stages, results):
        if isinstance(result, Exception):
            stage["cloud_error"] = type(result).__name__


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--langsmith", action="store_true")
    args = parser.parse_args()
    stages, databases = [], {}
    for scenario in sorted(args.source.glob("*/scenario.json")):
        folder = scenario.parent
        calls, databases[folder.name] = checkpoint_index(folder)
        stages.extend(stage_metrics(path.parent, calls) for path in sorted(folder.glob("*/result.json")))
    if args.langsmith:
        asyncio.run(verify_cloud(stages))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"stages": stages, "databases": databases}, ensure_ascii=False,
                                     indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
