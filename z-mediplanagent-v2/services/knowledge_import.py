"""Import data only. No source module, serialized object or existing DB is opened."""
from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

from infrastructure.data import Denied, decode, encode, fingerprint, require

from .knowledge import ROOT, evidence_id


def source_file(root, name, extension):
    path = root / name
    require(path.is_relative_to(root) and path.resolve() == path and path.suffix.lower() == extension
            and path.is_file() and path.stat().st_nlink == 1, "invalid_source_path")
    return path


def store(root, name, *, data=None, source=None):
    path = root / name
    require(path.parent == root and path.resolve() == path, "unsafe_destination")
    with TemporaryDirectory(dir=root) as staging:
        temp = Path(staging) / "pending"
        if source is not None:
            with source.open("rb") as stream, temp.open("xb") as out:
                copyfileobj(stream, out)
        else:
            temp.write_bytes(data)
        if source is not None:
            with temp.open("rb") as stream:
                require(file_digest(stream, "sha256").hexdigest() == path.stem, "source_changed")
        # Publish only the active manifest in place. All assets are content addressed.
        if name == "active.json":
            temp.replace(path)
        elif not path.exists():
            temp.rename(path)
        else:
            with path.open("rb") as old, temp.open("rb") as new:
                require(file_digest(old, "sha256").digest() == file_digest(new, "sha256").digest(),
                        "asset_mismatch")


def segments(unit, digest, pages):
    grouped = {}
    for block in unit["blocks"]:
        ref = block["evidence"]
        page = ref["page"]
        require(ref["source_sha256"] == digest and page in unit["pages"]
                and type(page) is int and 1 <= page <= pages, "invalid_page")
        if block["kind"] in ("page_number", "header", "footer"):
            continue
        caption = " ".join(x["text"] for x in block.get("captions", []))
        notes = " ".join(x["text"] for x in block.get("footnotes", []))
        body = "\n".join(x for x in (caption, block.get("text"), notes) if x).strip()
        if not body:
            continue
        table = block["kind"] == "table"
        title = (caption if table and caption else unit["title"])[:120]
        key = (page, title, "table" if table else unit["kind"])
        grouped.setdefault(key, []).append(body)
    for (page, title, kind), paragraphs in grouped.items():
        # Keep a locator for every contiguous slice, including long tables.
        text = "\n".join(paragraphs)
        for offset in range(0, len(text), 480):
            excerpt = text[offset:offset+480].strip()
            if excerpt:
                yield dict(page=page, title=title, kind=kind, scope=unit["scope"],
                           offset=offset, text=excerpt)


def document(base, target, name, item):
    raw = item["source"]
    digest = raw["sha256"]
    require(item["status"] == "processed" and item["quality"]["passed"] is True
            and raw["relative_path"] == name, "quality_not_passed")
    pages = item["quality"]["pages_expected"]
    pdf = source_file(base / "documents", name, ".pdf")
    with pdf.open("rb") as stream:
        require(stream.read(5) == b"%PDF-", "invalid_pdf")
        stream.seek(0)
        require(file_digest(stream, "sha256").hexdigest() == digest, "source_changed")
    chunks = source_file(base / "processed", item["products"]["chunks"], ".jsonl")
    require(chunks.is_relative_to(base / "processed" / "chunks" / raw["document_id"] / digest)
            and chunks.name == "units.jsonl" and chunks.parent.name.startswith(item["build_signature"][:12]),
            "wrong_product")
    info = dict(document=pdf.stem, version=digest, pages=pages,
                edition=(item.get("edition") or {}).get("label") or "版次待核",
                transcription=item["build_signature"])
    records, seen = {}, set()
    with chunks.open("rb") as lines:
        for line in lines:
            require(len(line) <= 16_000_000, "unit_too_large")
            unit = decode(line)
            require(unit["source_sha256"] == digest and unit["source_path"] == name
                    and unit["document_id"] == raw["document_id"], "wrong_version")
            seen.update(unit["pages"])
            for segment in segments(unit, digest, pages):
                key = evidence_id(info, segment)
                records[key] = segment
    require(records and seen == set(range(1, pages+1)), "incomplete_source")
    entries = dict(info=info, records=records)
    key = fingerprint(entries)
    store(target, digest + ".pdf", source=pdf)
    store(target, key + ".json", data=encode(entries))
    return dict(**info, index=key, count=len(records),
                searchable_pages=len({v["page"] for v in records.values()}))


def build(source, target=ROOT):
    base = Path(source).resolve(strict=True)
    require(target.resolve() == target, "unsafe_destination")
    target.mkdir(exist_ok=True, parents=True)
    inventory = source_file(base, "processed/metadata/inventory.json", ".json")
    documents = decode(inventory.read_bytes())["documents"]
    require(type(documents) is dict and 0 < len(documents) <= 500, "invalid_inventory")
    reports, failed = [], []
    for name, item in sorted(documents.items()):
        try:
            reports.append(document(base, target, name, item))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, Denied, RecursionError) as exc:
            failed.append(dict(document=Path(name).stem,
                               reason=str(exc) if isinstance(exc, Denied) else "invalid_data"))
    if not failed:
        store(target, "active.json", data=encode(reports))
    return dict(activated=not failed, documents=reports, failed=failed, attempts=0)
