"""Check the real V2 import and the versioned local read using an explicit parser fixture."""
import pytest

pymupdf = pytest.importorskip("pymupdf")
pytest.importorskip("filelock")
from research.knowledge.pipeline import process_document
from research.knowledge.source import write_json
from research.knowledge.catalog import candidates
from services.knowledge_import import build
from services.knowledge import read_many, search


class SinglePage:
    engine = {"name": "local test fixture"}

    def parse(self, source, frozen, batch_size, retry, logs):
        with pymupdf.open(frozen) as pdf:
            text = pdf[0].get_text().strip()
        block = {"type": "text", "content": text, "bbox": [0.08, 0.06, 0.43, 0.13]}
        table = {"type": "table", "content": "Rooms | Count\nHall | 1", "bbox": [0.1, 0.13, 0.43, 0.22]}
        return [{"page_idx": 0, "blocks": [block, table]}], text, []


def test_transfer_and_withdrawal(tmp_path, capsys):
    docs, processed, target = (tmp_path / item for item in ("documents", "processed", "knowledge"))
    pdf = docs / "papers" / "tiny.pdf"
    pdf.parent.mkdir(parents=True)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "Demo reception")
        page.insert_text((72, 129), "Rooms | Count\nHall | 1")
        doc.save(pdf)
    item = process_document(pdf, docs, processed, SinglePage(), {}, 1, 0, tmp_path, {}, False)
    assert item["status"] == "processed", item["quality"]
    inventory = processed / "metadata/inventory.json"
    write_json(inventory, {"documents": {"papers/tiny.pdf": item}})
    one, = candidates(processed, {"default": "check table"})
    assert one.kind == "table" and one.evidence[0]["page"] == 1
    from research.knowledge.__main__ import visual_index
    visual_index(processed)
    assert '"pages": [1]' in capsys.readouterr().out
    report = build(tmp_path, target)
    assert report["activated"] and report["attempts"] == 0
    hit, = search("reception", root=target)
    row = read_many([hit["id"]], target)[hit["id"]]
    assert row["page"] == 1 and row["version"] == item["source"]["sha256"]
    assert "Demo reception" in row["text"]
    assert search("reception", permitted=set(), root=target) == []
    original = (target / "active.json").read_bytes()
    pdf.write_bytes(pdf.read_bytes() + b"\n")
    retry = build(tmp_path, target)
    assert not retry["activated"] and retry["failed"][0]["reason"] == "source_changed"
    assert (target / "active.json").read_bytes() == original


def test_source_check_refuses_missing_or_changed_pinned_files(tmp_path):
    from research.knowledge.__main__ import check_sources
    from research.knowledge.source import sha256

    path = tmp_path / "books" / "guide.pdf"
    path.parent.mkdir()
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path)
    profile = {"books/guide.pdf": {"sha256": sha256(path), "page_count": 1}}
    assert check_sources(tmp_path, profile)["ready"]
    path.write_bytes(path.read_bytes() + b"\n")
    assert check_sources(tmp_path, profile)["pinned"]["books/guide.pdf"] == "changed"
    path.unlink()
    assert check_sources(tmp_path, profile)["pinned"]["books/guide.pdf"] == "missing"
    assert not check_sources(tmp_path, profile)["ready"]
