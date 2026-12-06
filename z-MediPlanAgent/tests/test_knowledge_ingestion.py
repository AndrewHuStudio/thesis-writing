import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

import pytest

pymupdf = pytest.importorskip("pymupdf")
pytest.importorskip("filelock")

from knowledge.ingestion.text.evidence import _restore_reviewed_clauses, normalized_box
from knowledge.ingestion.text.parsing import LocalParser, read_bundle
from knowledge.ingestion.text.pipeline import _recover_completed_build, reusable
from knowledge.ingestion.text.segmentation import _room_identity, _segment_clauses
from knowledge.ingestion.text.source import Source, sha256, snapshot, write_json


def write_pdf(path, content):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), content)
        doc.save(path)


def test_snapshot_is_immutable_when_source_is_replaced(tmp_path):
    path = tmp_path / "standard.pdf"
    write_pdf(path, "2024 edition")
    source, first = snapshot(path, tmp_path, tmp_path / "cache")
    replacement = tmp_path / "new.pdf"
    write_pdf(replacement, "later edition")
    replacement.replace(path)
    next_source, second = snapshot(path, tmp_path, tmp_path / "cache")
    assert source.document_id == next_source.document_id
    assert sha256(first) == source.sha256 != next_source.sha256 == sha256(second)
    assert not reusable(
        {"status": "processed", "source": source.record(), "build_signature": "one",
         "products": {"chunks": path.name}}, tmp_path, next_source, "one",
    )


def test_clauses_span_pages_without_joining_commentary_or_deleted_clause():
    def page(number, *items):
        evidence = {"page": number}
        blocks = [
            {"kind": kind, "text": content, "evidence": evidence}
            for kind, content in items
        ]
        return {"page": number, "parsed": True, "evidence": evidence,
                "blocks": blocks, "native_heading_lines": []}

    pages = [
        page(1, ("text", "5.2.2 （本条删除）"), ("text", "5.2.2A 门诊空间")),
        page(2, ("text", "1 公共区域"), ("table", "按表布置"), ("text", "5.2.3 候诊区域")),
        page(3, ("text", "5.2.2A 条文解释")),
    ]
    units = _segment_clauses(pages, {"body_pages": [1, 2], "commentary_pages": [3, 3]}, [])
    clauses = {unit["clause_id"]: unit for unit in units if unit["kind"] == "clause"}
    assert clauses["5.2.2"]["clause_status"] == "deleted"
    assert clauses["5.2.2A"]["pages"] == [1, 2]
    assert [block["kind"] for block in clauses["5.2.2A"]["blocks"]] == ["text", "text", "table"]
    assert units[-1]["scope"] == "commentary"


def _bundle(path, first, last):
    with ZipFile(path, "w") as archive:
        pages = [{"page_idx": i - 1, "blocks": []} for i in range(first, last + 1)]
        archive.writestr("structured_content.json", json.dumps({"pages": pages}))
        archive.writestr("markdown.md", "")


def test_retries_only_isolated_failed_page_after_successful_siblings_cached(tmp_path, monkeypatch):
    parser = LocalParser.__new__(LocalParser)
    parser.executable = tmp_path / "mineru-kit"
    parser.env = {}
    parser.timeout = 1
    parser.key = "v4"
    parser.cache = tmp_path / "cache"
    source = Source("standards/example.pdf", "digest", 3, 123, "clause", "standard", {})
    requested = []

    def simulate(command, **kwargs):
        span = command[command.index("--pages") + 1]
        requested.append(span)
        first, last = map(int, span.split("-"))
        if first <= 2 <= last and len(requested) <= 5:
            raise subprocess.CalledProcessError(1, command)
        _bundle(Path(command[command.index("-o") + 1]), first, last)

    monkeypatch.setattr(subprocess, "run", simulate)
    pages, _, errors = parser.parse(source, tmp_path / "source.pdf", 3, 0, tmp_path / "logs")
    assert [page["page_idx"] for page in pages] == [0, 2]
    assert [entry["page"] for entry in errors] == [2]
    requested_before_retry = len(requested)
    pages, _, errors = parser.parse(source, tmp_path / "source.pdf", 3, 0, tmp_path / "logs")
    assert requested[requested_before_retry:] == ["2-2"]
    assert [page["page_idx"] for page in pages] == [0, 1, 2]
    assert not errors


def test_rejects_wrong_page_coverage_and_invalid_evidence_box(tmp_path):
    path = tmp_path / "batch.zip"
    _bundle(path, 2, 3)
    with pytest.raises(ValueError, match="invalid page coverage"):
        read_bundle(path, 1, 2)
    assert normalized_box([0.1, 0.2, 0.8, 1]) == [0.1, 0.2, 0.8, 1]
    assert normalized_box([0, 0, float("nan"), 1]) is None
    assert normalized_box([0.5, 0.7, 0.3, 0.8]) is None


def test_reviewed_clause_insertion_requires_native_evidence_and_preserves_reading_order():
    original = [
        {"type": "table", "bbox": [0.1, 0.1, 0.9, 0.7], "content": "continued table"},
        {"type": "text", "bbox": [0.1, 0.81, 0.9, 0.85], "content": "8.1.4 following clause"},
    ]
    correction = {
        "clause_id": "8.1.3", "page": 79, "text": "8.1.3 verified clause",
        "bbox": [0.1, 0.78, 0.65, 0.8],
    }
    issues = []
    restored = _restore_reviewed_clauses(original, correction["text"], [correction], 79, issues)
    assert restored[1]["content"] == correction["text"]
    assert restored[1]["reviewed_native"] is True
    assert _restore_reviewed_clauses(restored, correction["text"], [correction], 79, issues) == restored
    assert _restore_reviewed_clauses(original, "", [correction], 79, issues) == original
    assert [entry["reason"] for entry in issues] == ["reviewed_clause_evidence_missing"]


def test_room_encoding_conflict_keeps_both_evidence_sources_without_selecting_a_code():
    appendix = {"value": "R3300404", "evidence": {"page": 231}}
    table = {"kind": "table", "text": "CT room R3330404", "evidence": {"page": 154}}
    identity = _room_identity(appendix, [table])
    assert identity["room_code_status"] == "conflict"
    assert identity["room_code"] is None
    assert identity["appendix_room_code"]["evidence"]["page"] == 231
    assert identity["ocr_room_code_candidates"] == [
        {"value": "R3330404", "origin": "source_transcription", "evidence": [{"page": 154}]},
    ]


def test_completed_build_is_recovered_before_inventory_publication(tmp_path):
    source = Source("standards/example.pdf", "digest", 1, 42, "clause", "standard", {})
    prefix = Path("metadata") / source.document_id / source.sha256 / "build"
    asset = tmp_path / "evidence.png"
    asset.write_bytes(b"expected raster")
    assets = prefix / "assets.json"
    write_json(tmp_path / assets, [{"path": "evidence.png"}])
    manifest = {
        "status": "processed", "source": source.record(), "build_signature": "same",
        "products": {"assets": assets.as_posix()},
    }
    write_json(tmp_path / prefix / "manifest.json", manifest)
    assert _recover_completed_build(tmp_path, source, "same") == manifest
    assert _recover_completed_build(tmp_path, source, "changed") is None
    asset.unlink()
    assert _recover_completed_build(tmp_path, source, "same") is None
