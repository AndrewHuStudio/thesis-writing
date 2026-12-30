"""Publish immutable knowledge builds and update the local inventory."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import traceback
import unicodedata
from uuid import uuid4

import pymupdf

from .evidence import prepare_evidence
from .quality import assess
from .segmentation import segment
from .source import atomic_write, sha256, snapshot, write_json


SCHEMA_VERSION = 2
IDENTIFIER = re.compile(r"\b(?:GB(?:\s*/\s*T)?|WS\s*/\s*T|JGJ(?:\s*/\s*T)?)\s*\d{2,6}\s*[-—－]\s*\d{4}\b")


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_lines(path: Path, records):
    atomic_write(path, "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records).encode())


def build_signature(profile, engine, batch_size):
    root = Path(__file__).parent
    implementation = {
        name: sha256(root / name) for name in (
            "source.py", "evidence.py", "segmentation.py", "quality.py", "parsing.py", "pipeline.py",
        )
    }
    values = [SCHEMA_VERSION, profile, engine, batch_size, pymupdf.VersionBind, implementation]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def reusable(old, processed, source, signature):
    compatible = (
        old.get("status") == "processed"
        and old.get("source", {}).get("sha256") == source.sha256
        and old.get("build_signature") == signature
        and all((processed / target).is_file() for target in old.get("products", {}).values())
        and "assets" in old.get("products", {})
    )
    if not compatible:
        return False
    try:
        assets = read_json(processed / old["products"]["assets"], None)
        return isinstance(assets, list) and bool(assets) and all(
            (processed / asset["path"]).is_file() for asset in assets
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _recover_completed_build(processed, source, signature):
    directory = processed / "metadata" / source.document_id / source.sha256
    for manifest in sorted(directory.glob("*/manifest.json"), reverse=True):
        try:
            candidate = read_json(manifest, {})
        except (OSError, ValueError):
            continue
        if reusable(candidate, processed, source, signature):
            return candidate
    return None


def _edition(source, frozen, profile):
    if profile and (source.sha256 != profile["sha256"] or source.pages != profile["page_count"]):
        return None
    with pymupdf.open(frozen) as pdf:
        pages = profile.get("edition_evidence_pages", [1, 2, 3])
        excerpts = {
            str(number): pdf[number - 1].get_text().strip()[:1500]
            for number in pages if number <= source.pages
        }
        body = profile.get("body_pages")
        commentary = profile.get("commentary_pages")
        if body:
            for number in (body[0], body[1], commentary[0]):
                excerpts[str(number)] = pdf[number - 1].get_text().strip()[:500]
    return {
        "label": profile.get("edition"),
        "effective_from": profile.get("effective_from"),
        "status": "pinned_local_edition" if profile else "source_identity_only",
        "revision_notice": profile.get("revision_notice"),
        "primary_source": profile.get("primary_source"),
        "body_pages": profile.get("body_pages"),
        "commentary_pages": profile.get("commentary_pages"),
        "native_evidence": excerpts,
    }


def _record_cover_identifiers(edition, parsed):
    reported = {}
    for number, text in edition["native_evidence"].items():
        if int(number) <= 3:
            for match in IDENTIFIER.findall(unicodedata.normalize("NFKC", text)):
                reported.setdefault(" ".join(match.split()), {"page": int(number), "origin": "source_native_text"})
    for page in parsed:
        if page["page_idx"] >= 3:
            break
        text = " ".join(block.get("content", "") for block in page["blocks"] if isinstance(block.get("content"), str))
        for match in IDENTIFIER.findall(unicodedata.normalize("NFKC", text)):
            reported.setdefault(" ".join(match.split()), {"page": page["page_idx"] + 1, "origin": "source_transcription"})
    edition["reported_identifiers"] = reported


def process_document(path, documents, processed, parser, profiles, batch_size, retry, logs, previous, rebuild):
    cache = processed / "metadata" / "cache"
    source, frozen = snapshot(path, documents, cache / "sources")
    relative = source.relative_path
    profile = profiles.get(relative, {})
    signature = build_signature(profile, parser.engine, batch_size)
    old = previous.get(relative, {})
    if not rebuild and reusable(old, processed, source, signature):
        print(f"{relative}: unchanged", flush=True)
        return old
    if not rebuild and (completed := _recover_completed_build(processed, source, signature)):
        print(f"{relative}: recovered completed build", flush=True)
        return completed
    edition = _edition(source, frozen, profile)
    if edition is None:
        return {
            "status": "version_conflict", "source": source.record(), "expected_version": profile,
            "blocking": [{"reason": "pinned_source_does_not_match"}],
        }
    parsed, markdown, failures = parser.parse(source, frozen, batch_size, retry, logs)
    _record_cover_identifiers(edition, parsed)
    run_key = f"{signature[:12]}-{uuid4().hex[:12]}"
    pages, issues = prepare_evidence(source, frozen, parsed, processed, run_key, failures, profile)
    units = segment(source, pages, profile, frozen, issues)
    qa = assess(source, pages, units, issues, profile, processed)
    if sha256(path) != source.sha256:
        qa["blocking"].append({"reason": "source_changed_during_processing"})
        qa["passed"] = False

    prefix = Path(source.document_id) / source.sha256 / run_key
    inventory = {
        "schema_version": SCHEMA_VERSION, "status": "processed" if qa["passed"] else "needs_retry",
        "built_at": timestamp(), "build_signature": signature,
        "source": source.record(), "edition": edition, "engine": parser.engine,
        "backends": {"small_model": "onnx", "vlm": "llama-cpp", "weights": "local"},
        "evidence_renderer": {"name": "PyMuPDF", "version": pymupdf.VersionBind},
        "source_snapshot": frozen.relative_to(processed).as_posix(),
        "products": {
            "chunks": (Path("chunks") / prefix / "units.jsonl").as_posix(),
            "tables": (Path("tables") / prefix / "tables.jsonl").as_posix(),
            "markdown": (Path("markdown") / prefix / "mineru.md").as_posix(),
            "page_evidence": (Path("metadata") / prefix / "pages.jsonl").as_posix(),
            "quality": (Path("metadata") / prefix / "quality.json").as_posix(),
            "assets": (Path("metadata") / prefix / "assets.json").as_posix(),
        },
        "quality": {key: value for key, value in qa.items() if key != "review_items"},
    }
    for index, unit in enumerate(units, 1):
        start = unit["pages"][0]
        last = unit["pages"][-1]
        block_ids = [block["evidence"]["id"] for block in unit["blocks"]]
        anchor = unit.get("clause_id") or unit.get("room_number")
        position = block_ids[0] if block_ids else [start, last, index]
        identity = [source.document_id, source.sha256, unit["kind"], start, anchor, position]
        unit_id = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
        unit.update({
            "schema_version": SCHEMA_VERSION, "unit_id": unit_id, "document_id": source.document_id,
            "source_path": relative, "source_sha256": source.sha256, "edition": edition["label"],
            "parser_tier": source.tier,
        })
    products = inventory["products"]
    write_lines(processed / products["chunks"], units)
    write_lines(
        processed / products["tables"],
        ({"unit_id": unit["unit_id"], **block} for unit in units for block in unit["blocks"]
         if block["kind"] == "table"),
    )
    write_lines(
        processed / products["page_evidence"],
        ({key: value for key, value in page.items() if key != "blocks"} for page in pages),
    )
    atomic_write(processed / products["markdown"], markdown.encode())
    write_json(processed / products["quality"], qa)
    assets = [page["evidence"]["page_image"] for page in pages if page["evidence"]["page_image"]]
    assets.extend(
        block["evidence"]["crop"] for page in pages for block in page["blocks"] if "crop" in block["evidence"]
    )
    write_json(processed / products["assets"], assets)
    write_json(processed / "metadata" / prefix / "manifest.json", inventory)
    print(f"{relative}: {inventory['status']}, {qa['pages_parsed']}/{source.pages} pages", flush=True)
    return inventory


def process_job(name, path, documents, processed, parser, profiles, batch_size, retry, logs, previous, rebuild):
    """Run in an isolated process because MuPDF has process-global state."""
    try:
        return process_document(path, documents, processed, parser, profiles, batch_size, retry, logs, previous, rebuild)
    except Exception as exc:
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "errors.log").open("a", encoding="utf-8") as report:
            report.write(f"{timestamp()} {name}\n{traceback.format_exc()}\n")
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
