"""Build source-backed page and block evidence from a frozen PDF."""

from contextlib import contextmanager
from io import StringIO
import math
from pathlib import Path
import re
import sys
import unicodedata

import pymupdf

from .source import CLAUSE_ID, Source, atomic_write, sha256


VISUAL = {"image", "table", "equation", "chart", "figure"}
ROOM_TITLE = re.compile(r"^\s*(\d{1,3})[.．、]\s*(\S.{1,72})$")


@contextmanager
def pdf_messages():
    with StringIO() as messages:
        pymupdf.TOOLS.reset_mupdf_warnings()
        pymupdf.set_messages(stream=messages)
        try:
            yield messages
        finally:
            pymupdf.set_messages(stream=sys.stderr)


def _take_diagnostics(messages):
    lines = (messages.getvalue() + "\n" + pymupdf.TOOLS.mupdf_warnings()).splitlines()
    messages.seek(0)
    messages.truncate()
    return list(dict.fromkeys(line.strip() for line in lines if line.strip()))


def normalized_box(value) -> list[float] | None:
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        return None
    if any(type(item) not in (float, int) or not math.isfinite(item) for item in value):
        return None
    x0, y0, x1, y1 = value
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        return None
    return list(value)


def region(rect: pymupdf.Rect, box: list[float]) -> pymupdf.Rect:
    x0, y0, x1, y1 = box
    return pymupdf.Rect(
        rect.x0 + rect.width * x0, rect.y0 + rect.height * y0,
        rect.x0 + rect.width * x1, rect.y0 + rect.height * y1,
    )


def render(page, path: Path, dpi: int, clip=None) -> dict:
    pixmap = page.get_pixmap(dpi=dpi, clip=clip, alpha=False, annots=True)
    atomic_write(path, pixmap.tobytes("png"))
    return {"dpi": dpi, "width": pixmap.width, "height": pixmap.height, "sha256": sha256(path)}


def _auxiliary_text(items):
    return [
        {"text": item.get("content", ""), "bbox": normalized_box(item.get("bbox"))}
        for item in items if isinstance(item, dict) and item.get("content")
    ]


def _native_clause_numbers(text):
    return sorted({
        re.sub(r"\s+", "", match[1]).replace("·", ".")
        for line in text.splitlines()
        if (match := CLAUSE_ID.match(unicodedata.normalize("NFKC", line)))
    })


def _restore_reviewed_clauses(raw_blocks, native, corrections, page, issues):
    existing = {
        number for block in raw_blocks if block.get("type") in {"text", "paragraph_title"}
        and isinstance(block.get("content"), str)
        for number in _native_clause_numbers(block["content"].split("\n", 1)[0])
    }
    augmented = list(raw_blocks)
    for correction in corrections:
        if correction["page"] != page or correction["clause_id"] in existing:
            continue
        bbox = normalized_box(correction["bbox"])
        if correction["text"] not in native or not bbox:
            issues.append({"page": page, "reason": "reviewed_clause_evidence_missing", "clause_id": correction["clause_id"]})
            continue
        index = next((
            index for index, block in enumerate(augmented)
            if (box := normalized_box(block.get("bbox"))) and box[1] > bbox[1]
        ), len(augmented))
        augmented.insert(index, {
            "type": "text", "content": correction["text"], "bbox": bbox,
            "reviewed_native": True,
        })
    return augmented


def _block(parsed: dict, index: int, common: dict, page, processed, prefix, dpi, issues) -> dict:
    block_id = f"{common['page']:04d}-{index:04d}"
    box = normalized_box(parsed.get("bbox"))
    kind = parsed.get("type", "unknown")
    text = parsed.get("content", "")
    if not isinstance(text, str):
        raise ValueError("MinerU block content must be text")
    evidence = {**common, "id": block_id, "bbox": box, "precision": "region" if box else "page"}
    captions = _auxiliary_text(parsed.get("captions") or [])
    footnotes = _auxiliary_text(parsed.get("footnotes") or [])
    if not box:
        issues.append({"page": common["page"], "block": block_id, "reason": "missing_region"})
    if "\ufffd" in text or re.search(r"\(cid:\d+\)", text):
        issues.append({"page": common["page"], "block": block_id, "reason": "transcription_encoding_suspect"})
    reviewed = bool(parsed.get("reviewed_native"))
    if (kind in VISUAL or reviewed) and box:
        relative = prefix / f"{block_id}.png"
        evidence["crop"] = {
            "path": relative.as_posix(),
            **render(page, processed / relative, dpi, region(page.rect, box)),
        }
    origin = "source_native_text" if reviewed else "source_transcription"
    if kind in {"image", "chart", "figure"}:
        origin = "machine_ocr_candidate" if parsed.get("sub_type") == "text_image" else "model_description"
        if not text:
            origin = "source_layout"
    if kind == "table" and common["profile"] in {"room", "illustrated"}:
        issues.append({"page": common["page"], "block": block_id, "reason": "architectural_table_values_unverified"})
    if kind == "table" and not text.strip():
        issues.append({"page": common["page"], "block": block_id, "reason": "table_without_transcription"})
    if kind in {"image", "chart", "figure"} and common["profile"] in {"room", "illustrated"}:
        issues.append({"page": common["page"], "block": block_id, "reason": "drawing_labels_unverified"})
    return {
        "kind": kind, "text": text, "origin": origin, "captions": captions, "footnotes": footnotes,
        "source_image_type": parsed.get("sub_type"),
        "continues_previous": parsed.get("continues_prev", False),
        "source_segments": parsed.get("source_segments", []),
        "reviewed_against_page": reviewed,
        "evidence": evidence,
    }


def prepare_evidence(
    source: Source, frozen: Path, parsed_pages: list[dict], processed: Path, run_key: str,
    failures: list[dict], profile: dict,
) -> tuple[list[dict], list[dict]]:
    by_number = {page["page_idx"] + 1: page["blocks"] for page in parsed_pages}
    issues = list(failures)
    output = []
    prefix = Path("figures") / source.document_id / source.sha256 / run_key
    dpi = 216 if source.tier == "advanced" else 144
    with pdf_messages() as messages, pymupdf.open(frozen) as pdf:
        open_warnings = _take_diagnostics(messages)
        if open_warnings:
            issues.append({"reason": "pdf_open_warning", "message": open_warnings})
        for number, page in enumerate(pdf, 1):
            relative = prefix / f"page-{number:04d}.png"
            common = {
                "page": number, "document_id": source.document_id, "source_sha256": source.sha256,
                "profile": source.profile, "pdf_page_label": page.get_label() or None,
                "page_image": {"path": relative.as_posix()},
            }
            try:
                common["page_image"].update(render(page, processed / relative, dpi))
            except Exception as exc:
                issues.append({"page": number, "reason": "render_failed", "error": str(exc)})
                common["page_image"] = None
            raw_blocks = by_number.get(number, [])
            bounds = profile.get("body_pages")
            native_clause_numbers = []
            blocks_for_evidence = raw_blocks
            if bounds and bounds[0] <= number <= bounds[1]:
                native = page.get_text()
                native_clause_numbers = _native_clause_numbers(native)
                blocks_for_evidence = _restore_reviewed_clauses(
                    raw_blocks, native, profile.get("reviewed_clauses", []), number, issues,
                )
            if number in by_number and not raw_blocks:
                issues.append({"page": number, "reason": "empty_parse_check_source"})
            if any(block.get("type") in {"error", "broken_page"} for block in raw_blocks):
                issues.append({"page": number, "reason": "parser_reported_page_error"})
            blocks = []
            for index, parsed in enumerate(blocks_for_evidence, 1):
                try:
                    blocks.append(_block(parsed, index, common, page, processed, prefix, dpi, issues))
                except Exception as exc:
                    issues.append({"page": number, "block": index, "reason": "block_evidence_failed", "error": str(exc)})
            try:
                top = page.get_text(clip=region(page.rect, [0, 0, 1, 0.22]))
            except Exception as exc:
                top = ""
                issues.append({"page": number, "reason": "native_text_failed", "error": str(exc)})
            warnings = _take_diagnostics(messages)
            if warnings:
                issues.append({"page": number, "reason": "pdf_evidence_warning", "message": warnings})
            output.append({
                "page": number, "parsed": number in by_number, "raw_block_count": len(raw_blocks),
                "evidence": common, "native_heading_lines": top.splitlines(),
                "native_clause_numbers": native_clause_numbers, "blocks": blocks,
            })
    return output, issues
