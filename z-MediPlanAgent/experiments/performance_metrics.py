"""Audit Phase 1 raw events or a performance_run group. No model or external access."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from contextlib import closing
from time import perf_counter

from checkpoint_storage import PackedCheckpoints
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
                typ, raw = PackedCheckpoints.unpack((typ, raw))
                if typ != "msgpack":
                    raise ValueError("Channel breakdown requires Phase 1 msgpack")
                item = ormsgpack.unpackb(raw, option=ormsgpack.OPT_NON_STR_KEYS, ext_hook=lambda code, b: b)
                for name, value in item["channel_values"].items():
                    tally[name] += len(ormsgpack.packb(value))
            data["channel_estimates"] = dict(tally)
        return data
    finally:
        conn.close()


def repack(source, target, restore=False):
    """Copy a closed laboratory archive to an exclusively created file and verify every row."""
    before = disk(source)
    if not before:
        raise ValueError("Missing source")
    target.touch(exist_ok=False)
    started = perf_counter()
    uri = source.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as old, closing(sqlite3.connect(target)) as new:
        old.backup(new)
        with new:
            for table, column in (("writes", "value"), ("checkpoints", "checkpoint")):
                rows = old.execute(f"SELECT rowid,type,{column} FROM {table}")
                for row, kind, value in rows:
                    if restore:
                        updated = PackedCheckpoints.unpack((kind, value))
                    else:
                        updated = PackedCheckpoints.pack((kind, value))
                    if updated[0] != kind:
                        new.execute(f"UPDATE {table} SET type=?,{column}=? WHERE rowid=?", (*updated, row))
        new.execute("VACUUM")
        seconds = perf_counter()-started
        assert new.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        for (table,) in old.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            if not table.isidentifier():
                raise ValueError("Unexpected table")
            query = f'SELECT * FROM "{table}" ORDER BY rowid'
            columns = [r[1] for r in old.execute(f'PRAGMA table_info("{table}")')]
            for a, b in zip(old.execute(query), new.execute(query), strict=True):
                if table in ("checkpoints", "writes"):
                    i = columns.index("type")
                    a = a[:i] + PackedCheckpoints.unpack(a[i:i+2]) + a[i+2:]
                    b = b[:i] + PackedCheckpoints.unpack(b[i:i+2]) + b[i+2:]
                if a != b:
                    raise ValueError(f"Copy differs in {table}")
    return dict(before=before, after=disk(target), seconds=round(seconds, 4), integrity="ok")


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


def quality(directory, key):
    """Independently rebuild a completed delivery from the exact historical dependency versions."""
    from tools.layout_geometry.audit import fingerprint
    from tools.reviewer.floor import build_report
    from tools.reviewer.recheck import coverage
    from tools.ground_program import validate_ground_brief
    from tools.layout18.formal import validate_organization, validate_study

    res = load(directory/"result.json")
    if res["status"] != "completed":
        return {"status": res["status"], "stop": res["stop_reason"]}
    handoff = res["completion"]
    versions = handoff["sources"] | {"floor_layout": handoff["artifact"]["revision"],
                                     "ground_study": handoff["study_revision"],
                                     "floor_review_report": handoff["review"]["artifact"]["revision"]}
    db = directory.parent/"project.sqlite3"
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as conn:
        records = {}
        for name, rev in versions.items():
            value, = conn.execute("SELECT value FROM artifact_revisions WHERE key=? AND revision=?",
                                  (name, rev)).fetchone()
            records[name] = (rev, json.loads(value))
    def read(keys):
        return {k: records[k] for k in keys}
    with ZipFile(INPUT) as archive:
        base = json.loads(archive.read(key+".json"))
    brief, org, study, floor, report = [records[k][1] for k in ("design_brief", "ground_organization",
                                                               "ground_study", "floor_layout", "floor_review_report")]
    validate_ground_brief(brief, read)
    validate_organization(org, read)
    validate_study(study, read)
    plan = floor["plan"]
    assert plan == study["plans"][handoff["candidate"]-1]
    assert all(versions[k] == v for k, v in report["sources"].items())
    assert fingerprint(plan) == handoff["geometry_sha256"] == report["planId"]
    measured = build_report({"floor_revision": versions["floor_layout"]}, read)
    assert fingerprint(measured) == fingerprint(report)
    assert all(row["doorIds"] and row["indoorM"] > 0 for row in report["routes"])
    assert handoff["review"]["coverage"] == coverage(report)
    case = brief["ground_program"]["case"]
    reference = base["design_brief"]["ground_program"]["case"]
    fields = ("departments", "hospital", "floors", "acute", "inpatient", "lab", "pharmacy", "imaging")
    changes = {k: [reference[k], case[k]] for k in fields if case[k] != reference[k]}
    functionality = Counter((r["group"], r["kind"]) for r in plan["rooms"])
    original = Counter((r["group"], r["kind"]) for r in base["floor_layout"]["plan"]["rooms"])
    details = {k: report["metrics"].get(k) for k in ("staff_wait", "clean_pairs", "waste_public")}
    geometry = {k: plan["metrics"].get(k) for k in
                ("collisions", "outside_m2", "fixed_overlap_m2", "area_error", "reachable", "clinics")}
    return dict(status="rechecked", versions=versions, measured=geometry, brief_rows=len(brief["rooms"]),
                mode=study["method"].get("mode"), seed=study["method"]["seed"],
                candidates=len(study["plans"]), selected=handoff["candidate"], differences=changes,
                rooms=len(plan["rooms"]), missing_vs_original=[[g,k,n] for (g,k),n in (original-functionality).items()],
                added_vs_original=[[g,k,n] for (g,k),n in (functionality-original).items()],
                entries=len(report["entries"]), opening_kinds=dict(Counter(d["kind"] for d in plan["doors"])),
                roles=dict(Counter(r["role"] for r in report["routes"])), coverage=coverage(report),
                patient=report["indoor"].get("patient"), issues=dict(Counter(i["code"] for i in report["issues"])),
                unverified=report["unverified"], not_evaluated=report["not_evaluated"],
                geometry=report["planId"], report=fingerprint(report), findings=details,
                restored_from=handoff.get("restored_from"))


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
    parser.add_argument("--check", action="store_true", help="Remeasure finished deliveries")
    parser.add_argument("--copy", type=Path, help="Fresh file in the performance workspace")
    parser.add_argument("--legacy", action="store_true", help="Write an uncompressed Phase 1 copy")
    args = parser.parse_args()
    if args.copy:
        if not args.db or not args.copy.resolve().is_relative_to(OUT.resolve()):
            parser.error("Choose --db and an unused --copy under workspace/acceptance/performance")
        print(dump(repack(args.db, args.copy, args.legacy)))
    elif args.db:
        print(dump(disk(args.db, args.fields)))
    elif args.original:
        print(dump(historical(args.original)))
    elif args.group:
        root = OUT/args.group
        group = group_data(root)
        if args.check:
            for name, row in group.items():
                row["quality"] = quality(root/name/row["stages"][-1]["name"], name)
        print(dump(group))
    else:
        parser.error("Choose a group, --original or --db")
