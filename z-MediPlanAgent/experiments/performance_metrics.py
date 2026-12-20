"""Audit Phase 1 raw events or a performance_run group. No model or external access."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile

import ormsgpack

from experiments.performance_run import INPUT, OUT, dump, load, size


def overlap_seconds(intervals):
    """Length of a union of wall-clock intervals, including nested/parallel calls once."""
    end = total = 0
    for start, stop in sorted(intervals):
        total += max(0, stop - max(end, start))
        end = max(end, stop)
    return round(total, 4)


def actions(events):
    pending, rows = {}, []
    for event in events:
        kind, task = event["kind"], event.get("task_id")
        if kind == "model_finished":
            row = dict(agent=event["agent"], tools=[], **(event.get("usage") or {}))
            pending[task] = row
            rows.append(row)
        elif kind == "tool_result" and task in pending:
            pending[task]["tools"].append(event["receipt"]["tool"])
    return rows


def disk(path, fields=False):
    if not path.exists():
        return {}
    # Run after close. Never ignore a non-empty WAL or migrate the source.
    wal = Path(str(path) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("Close and checkpoint the benchmark before the immutable audit")
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        data = dict(file=path.stat().st_size)
        for table, field in (("checkpoints", "checkpoint"), ("writes", "value"), ("state_writes", "request"),
                             ("artifact_revisions", "value"), ("project_state", "value")):
            if table in tables:
                count, length = conn.execute(
                    f"SELECT count(*),sum(length(cast({field} as blob))) FROM {table}").fetchone()
                data[table] = dict(rows=count, bytes=length or 0)
        if "writes" in tables:
            data["write_channels"] = dict(conn.execute(
                "SELECT channel,sum(length(value)) FROM writes GROUP BY channel"))
        if fields and "checkpoints" in tables:
            tally = Counter()
            for typ, raw in conn.execute("SELECT type,checkpoint FROM checkpoints"):
                if typ != "msgpack":
                    raise ValueError("Channel breakdown requires Phase 1 msgpack")
                item = ormsgpack.unpackb(raw, option=ormsgpack.OPT_NON_STR_KEYS, ext_hook=lambda code, b: b)
                for name, value in item["channel_values"].items():
                    tally[name] += len(ormsgpack.packb(value))
            data["channel_estimates"] = dict(tally)
        return data
    finally:
        conn.close()


def timeline(profile):
    """Return per-request samples, inclusive spans by function and unions by category."""
    intervals = defaultdict(list)
    requests, failed = [], {}
    for row in profile:
        if row["kind"] == "model_failed":
            failed.setdefault(row["task"], []).append(row["at"])
    for row in profile:
        end = row.get("end")
        kind = row["kind"]
        if "parts" in row:
            if end is None:
                end = next((t for t in failed.get(row["task"], []) if t >= row["at"]), None)
            requests.append(dict(role=row["role"], start=row["at"], completed="end" in row,
                                 seconds=round(end-row["at"], 5) if end is not None else None,
                                 parts=row["parts"], cached=row.get("cached"), db=row["db"], wal=row["wal"]))
        if end is not None:
            intervals[kind].append((row["at"], end))
    spans = {k: dict(calls=len(v), total=round(sum(b-a for a, b in v), 4), union=overlap_seconds(v))
             for k, v in intervals.items()}
    geometry = [span for k in ("explore", "reassess", "refine_plan", "build_report") for span in intervals[k]]
    return dict(requests=requests, spans=spans, geometry_inclusive_s=overlap_seconds(geometry))


def aggregate(paths):
    offset, events, stages, reads = 0, [], [], set()
    first = None
    counts, tools, tool_ms = Counter(), Counter(), Counter()
    agents = defaultdict(Counter)
    for path in paths:
        timing = load(path/"timing.json")
        profile = load(path/"profile.json") if (path/"profile.json").exists() else []
        rows = [json.loads(line) for line in (path/"events.jsonl").read_text("utf8").splitlines()
                if line.startswith("{")]
        events.extend(rows)
        times = iter(r["at"] for r in profile if r["kind"] == "tool_result")
        for event in rows:
            kind, role = event["kind"], event.get("agent")
            if kind in ("model_failed", "task_budget_exhausted", "delegated", "task_started"):
                counts[kind] += 1
            if event.get("retrying"):
                counts["retry"] += 1
            if kind == "context_prepared":
                agents[role]["peak_prepared_bytes"] = max(agents[role]["peak_prepared_bytes"], event["context_bytes"])
            if kind != "tool_result":
                continue
            at = next(times, None)
            receipt = event["receipt"]
            name, ok = receipt["tool"], receipt["ok"]
            tools[name] += 1
            tool_ms[name] += receipt.get("elapsed_ms", 0)
            counts["non_success"] += int(not ok)
            data = receipt.get("data")
            if ok and name in ("program_ground_floor", "organize_ground_floor", "select_ground_floor") and first is None:
                first = None if at is None else round(at+offset, 4)
            if name not in ("read_artifact", "read_state"):
                continue
            counts[name] += 1
            counts["read_receipt_bytes"] += size(receipt)
            counts["invalid_reads"] += int(not ok)
            if ok:
                key = (event["task_id"], name, sha256(dump(data).encode()).digest())
                counts["identical_reads"] += int(key in reads)
                reads.add(key)
        stages.append(dict(name=path.name, seconds=timing["seconds"], status=timing.get("status"),
                           stop=timing.get("stop"), **timeline(profile)))
        offset += timing["seconds"]
    for row in actions(events):
        ledger = agents[row["agent"]]
        for key in ("input_tokens", "output_tokens"):
            ledger[key] += row.get(key, 0)
        ledger["calls"] += 1
        ledger["artifact_only"] += int(row["tools"] == ["read_artifact"])
    for stage in stages:
        for req in stage["requests"]:
            ledger = agents[req["role"]]
            ledger["request_seconds"] += req["seconds"] or 0
            if req["cached"] is not None:
                ledger["cache_reported"] += 1
                ledger["cache_tokens"] += req["cached"]
    for key in ("calls", "input_tokens", "output_tokens", "artifact_only"):
        counts[key] = sum(a[key] for a in agents.values())
    return dict(seconds=round(offset, 3), first_program_s=first, stages=stages, totals=dict(counts),
                roles=dict(agents), tools=dict(tools), inclusive_ms=dict(tool_ms))


def historical(root):
    with ZipFile(INPUT) as archive:
        return {k: aggregate([root/s["name"] for s in json.loads(archive.read(k+".json"))["stages"]])
                for k in "ABCDEFGI"}


def group_data(root):
    data = {}
    for path in sorted(root.glob("*/design")):
        stages = [p for p in (path, path.parent/"extend") if (p/"timing.json").exists()]
        if stages:
            data[path.parent.name] = aggregate(stages)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", nargs="?")
    parser.add_argument("--original", type=Path)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--fields", action="store_true")
    args = parser.parse_args()
    if args.db:
        print(dump(disk(args.db, args.fields)))
    elif args.original:
        print(dump(historical(args.original)))
    elif args.group:
        print(dump(group_data(OUT/args.group)))
    else:
        parser.error("Choose a group, --original or --db")
