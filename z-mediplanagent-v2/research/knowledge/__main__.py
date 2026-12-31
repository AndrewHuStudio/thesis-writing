"""Command-line interface for local MediPlan knowledge ingestion."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

from filelock import FileLock

from .parsing import LocalParser
from .pipeline import process_job, read_json, timestamp
from .source import atomic_write, sha256, write_json


def positive(value):
    amount = int(value)
    if amount < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return amount


def arguments():
    workspace = Path(__file__).resolve().parents[2] / "workspace"
    knowledge = workspace.parent / "knowledge" / "source"
    default_install = Path(os.environ.get("MEDIPLAN_MINERU_ROOT", workspace / "mineru"))
    kit = Path(".venv/Scripts/mineru-kit.exe" if os.name == "nt" else ".venv/bin/mineru-kit")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=Path, default=knowledge / "documents")
    parser.add_argument("--processed", type=Path, default=knowledge / "processed")
    parser.add_argument("--logs", type=Path, default=workspace / "logs/knowledge")
    parser.add_argument("--mineru-kit", type=Path, default=default_install / kit)
    parser.add_argument("--mineru-home", type=Path, default=default_install / "runtime")
    parser.add_argument("--profiles", type=Path, default=Path(__file__).with_name("profiles.json"))
    selector = parser.add_mutually_exclusive_group()
    selector.add_argument("--check-sources", action="store_true", help="check pinned PDF versions without parsing")
    selector.add_argument("--visual-index", action="store_true", help="list local figure and table locators only")
    selector.add_argument("--pilot", action="store_true", help="process the two pinned representative sources")
    selector.add_argument("--file", action="append", help="PDF path relative to the documents directory")
    parser.add_argument("--batch-size", type=positive, default=24)
    parser.add_argument("--jobs", type=positive, default=1)
    parser.add_argument("--timeout", type=positive, default=1800, help="seconds per MinerU attempt")
    parser.add_argument("--retry", type=int, choices=range(4), default=1)
    parser.add_argument("--rebuild", action="store_true", help="regenerate outputs from cached MinerU bundles")
    return parser.parse_args()


def _discover(documents):
    return {
        path.relative_to(documents).as_posix(): path
        for path in sorted(documents.rglob("*"))
        if path.suffix.lower() == ".pdf" and path.is_file() and path.resolve() == path
    }


def check_sources(documents, profiles):
    """This checks source identity only. The processing and import gates still apply."""
    files = _discover(documents.resolve())
    pinned = {}
    for name, profile in profiles.items():
        path = files.get(name)
        if not path:
            status = "missing"
        elif sha256(path) != profile["sha256"]:
            status = "changed"
        else:
            status = "matched"
        pinned[name] = status
    return dict(discovered=len(files), pinned=pinned,
                ready=bool(pinned) and all(item == "matched" for item in pinned.values()))


def visual_index(processed):
    from .catalog import candidates
    policies = read_json(Path(__file__).with_name("policies.json"), {})["profiles"]
    for item in candidates(processed, policies):
        print(json.dumps(dict(id=item.id, kind=item.kind, document=item.source["path"],
                              pages=sorted({row["page"] for row in item.evidence}),
                              duplicate_of=item.duplicate_of), ensure_ascii=False))


def _report(meta, summary):
    local_time = datetime.fromisoformat(summary["updated_at"]).astimezone(timezone(timedelta(hours=8)))
    rows = [
        "# MediPlan Knowledge 加工质量报告",
        "",
        f"生成时间（北京时间） {local_time.isoformat(timespec='seconds')}",
        "",
        f"发现 {summary['source_documents_discovered']} 份 PDF。通过结构验收 "
        f"{summary['processed_documents']} 份，共加工 {summary['pages_parsed']} 页。",
        "",
        "| 资料 | 档位 | 状态 | 页数 | 条文 | 房间 | 章节 | 待复核记录 | 明细 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, entry in sorted(summary["documents"].items()):
        source, qa = entry.get("source", {}), entry.get("quality", {})
        kinds = qa.get("units_by_kind", {})
        target = entry.get("products", {}).get("quality")
        link = f"[质量 JSON](../{target})" if target else ""
        rows.append(
            f"| {name} | {source.get('tier', '—')} | {entry['status']} | "
            f"{qa.get('pages_parsed', 0)}/{source.get('pages', '—')} | {kinds.get('clause', 0)} | "
            f"{kinds.get('room', 0)} | {kinds.get('section', 0)} | "
            f"{sum(qa.get('review_counts', {}).values())} | {link} |"
        )
    rows.extend([
        "", "通过状态表示页范围、切分和证据的结构检查通过。尺寸、设备和图内文字仍按明细中的状态使用。",
        "完整哈希、版本身份和产物路径见 [版本清单](inventory.json)。",
    ])
    atomic_write(meta / "quality-report.md", ("\n".join(rows) + "\n").encode())


def run(args):
    if args.visual_index:
        visual_index(args.processed.resolve(strict=True))
        return 0
    profiles = read_json(args.profiles.resolve(strict=True), {})
    if args.check_sources:
        report = check_sources(args.documents, profiles)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report["ready"] else 2
    documents, processed = args.documents.resolve(strict=True), args.processed.resolve()
    if processed.is_relative_to(documents) or documents.is_relative_to(processed):
        raise ValueError("documents and processed directories must be separate")
    logs = args.logs.resolve()
    meta = processed / "metadata"
    meta.mkdir(parents=True, exist_ok=True)
    paths = _discover(documents)
    requested = sorted(profiles) if args.pilot else args.file
    selected = sorted({Path(name).as_posix() for name in requested}) if requested else sorted(paths)
    missing = sorted(set(selected) - paths.keys())
    if missing:
        raise ValueError(f"missing source PDFs: {', '.join(missing)}")
    if not selected:
        raise ValueError("no PDFs discovered")
    inventory_path = meta / "inventory.json"

    with FileLock(str(meta / "ingestion.lock"), timeout=0):
        previous = read_json(inventory_path, {}).get("documents", {})
        cache = meta / "cache" / "parse"
        parser = LocalParser(args.mineru_kit, args.mineru_home, cache, args.timeout)
        parser.verify_models()
        entries = {}
        for name, old in previous.items():
            if name not in paths:
                continue
            if old.get("source") and old["source"].get("sha256") != sha256(paths[name]):
                entries[name] = {"status": "source_changed", "previous_sha256": old.get("source", {}).get("sha256")}
            else:
                entries[name] = old
        if entries != previous:
            write_json(inventory_path, {"updated_at": timestamp(), "documents": entries})

        # Only completed entries are visible in the inventory. Old versions remain on disk.
        with ProcessPoolExecutor(max_workers=args.jobs) as executor:
            jobs = {
                executor.submit(
                    process_job, name, paths[name], documents, processed, parser, profiles, args.batch_size,
                    args.retry, logs, {name: previous[name]} if name in previous else {}, args.rebuild,
                ): name
                for name in selected
            }
            for job in as_completed(jobs):
                try:
                    entries[jobs[job]] = job.result()
                except Exception as exc:
                    entries[jobs[job]] = {"status": "worker_failed", "error": f"{type(exc).__name__}: {exc}"}
                write_json(inventory_path, {"updated_at": timestamp(), "documents": entries})
        active = [
            entry for entry in entries.values()
            if entry.get("status") == "processed" and entry.get("quality", {}).get("passed")
        ]
        summary = {
            "updated_at": timestamp(), "engine": parser.engine,
            "source_documents_discovered": len(paths),
            "selected": selected,
            "processed_documents": len(active),
            "pages_parsed": sum(entry["quality"]["pages_parsed"] for entry in active),
            "documents": entries,
        }
        write_json(meta / "quality-summary.json", summary)
        _report(meta, summary)
        print(json.dumps({
            "processed": len(active), "pages_parsed": summary["pages_parsed"],
            "selected": {name: entries[name]["status"] for name in selected},
        }, ensure_ascii=False), flush=True)
        return int(any(entries[name]["status"] != "processed" for name in selected))


if __name__ == "__main__":
    raise SystemExit(run(arguments()))
