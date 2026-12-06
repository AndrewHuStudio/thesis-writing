import hashlib
import json
from contextlib import closing

import numpy as np
import pytest

from knowledge.retrieval.api import ApiYi, ModelError
from knowledge.retrieval.corpus import load_corpus
from knowledge.retrieval.index import active_manifest, build_index, open_index
from knowledge.retrieval.search import rerank_shortlist, search


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")


def write_rows(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in content), encoding="utf-8")


@pytest.fixture
def corpus(tmp_path):
    processed = tmp_path / "processed"
    inventory_path = processed / "metadata/inventory.json"
    summary = tmp_path / "summary.json"
    name = "standards/医院设计.pdf"
    source_version = "d" * 64
    source = {"relative_path": name, "document_id": "hospital", "sha256": source_version}
    products = {"chunks": "chunks/build/units.jsonl", "tables": "tables/build/tables.jsonl"}
    entry = {"source": source, "status": "processed", "quality": {"passed": True},
             "products": products, "build_signature": "parse", "source_snapshot": "original.pdf",
             "edition": {"label": "GB 51039-2014（2024年版）", "status": "pinned_local_edition"}}
    inventory = {"documents": {name: entry}}
    write(inventory_path, inventory)
    (processed / "original.pdf").touch()

    def block(kind, id_, text, page=5, captions=()):
        return {"kind": kind, "text": text, "origin": "source_transcription",
                "evidence": {"id": id_, "page": page}, "captions": [{"text": t} for t in captions]}

    table = block("table", "e-table", "<tr><th>房间</th><th>数量</th></tr><tr><td>诊室</td><td>4</td></tr>",
                  captions=["表 5.1.1 诊室数量表"])
    drawing = block("image", "e-drawing", "", captions=["急诊诊室平面图"])

    def unit(id_, number, text, state, *extra, scope="body"):
        return {
            "unit_id": id_, "title": number, "kind": "clause", "scope": scope, "clause_id": number,
            "clause_status": state, "source_path": name, "document_id": "hospital",
            "source_sha256": source_version, "pages": [5], "page_evidence": [{"page": 5}],
            "blocks": [block("text", "e-" + id_, text), *extra],
        }

    units = [
        unit("u1", "5.1.1", "感染疾病门诊应设置独立出入口。", "transcribed", table, drawing),
        unit("u2", "5.1.2", "本条删除。", "deleted"),
        unit("u3", "5.1.3", "用于解释条文的段落。", "transcribed", scope="commentary"),
    ]
    unit_path = processed / products["chunks"]
    write_rows(unit_path, units)
    write_rows(processed / products["tables"], [{**table, "unit_id": "u1"}])
    visual = {
        "status": "enhanced", "id": "vision-drawing", "kind": "drawing", "signature": "vis",
        "model": "vision-model", "verification": "unverified_model_observations",
        "source": {"path": name, "sha256": source_version, "document_id": "hospital",
                   "build_signature": "parse", "foundation_build": "build"},
        "units": [{"unit_id": "u1"}], "evidence": [{"id": "e-drawing", "page": 5}],
        "knowledge": {"image_facts": [{"statement": "急诊诊室设置两个入口。", "evidence_ids": ["e-drawing"]}],
                      "inferences": ["推断不可入库"], "uncertain_items": ["待复核不可入库"]},
    }
    write(processed / "vision/approved.json", visual)
    write(summary, {
        "corpus_statuses": {"enhanced": 1, "needs_review": 1},
        "items": [
            {"id": "vision-drawing", "document": name, "kind": "drawing", "status": "enhanced",
             "evidence_ids": ["e-drawing"], "enhancement": "approved.json"},
            {"id": "vision-table", "document": name, "kind": "table", "status": "needs_review",
             "evidence_ids": ["e-table"], "enhancement": "intentionally-absent.json"},
        ],
    })
    return processed, summary, inventory_path, inventory, unit_path, units


class FakeApi:
    embedding_model = "fixture-embedding"
    embedding_key = "fixture-config"
    rerank_model = "fixture-rerank"

    def __init__(self):
        self.input = []
        self.fail_embedding = False

    def embed(self, texts):
        if self.fail_embedding:
            raise ModelError("simulated embedding failure")
        self.input.extend(texts)
        vectors = np.array([np.frombuffer(hashlib.sha256(text.encode()).digest(), dtype="uint8")[:5]
                            for text in texts], dtype="<f4")
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True), len(texts)

    def rerank(self, query, texts):
        return [0.99 if "平面图" in text else 0.01 for text in texts], len(texts)


def test_projection_excludes_pending_enrichment_but_keeps_table_and_drawings(corpus):
    processed, summary, *_ = corpus
    records, _ = load_corpus(processed, summary)
    assert len(records) == 5
    drawing = next(record for record in records.values() if record.kind == "drawing")
    table = next(record for record in records.values() if record.kind == "table")
    assert drawing.meta["unit_ids"] == ["u1"]
    assert drawing.meta["target_evidence_ids"] == ["e-drawing"]
    assert drawing.meta["source"]["snapshot"] == "original.pdf"
    assert drawing.meta["vision"]["id"] == "vision-drawing"
    assert "两个入口" in drawing.text
    assert "不可入库" not in drawing.text
    assert "诊室 | 4" in table.text
    assert table.meta["vision"] is None
    assert sum(record.meta["normative"] for record in records.values()) == 1


def test_incremental_build_failure_preserves_published_index_then_updates(tmp_path, corpus):
    processed, summary, _, _, path, units = corpus
    index = tmp_path / "index.sqlite3"
    api = FakeApi()
    initial = build_index(index, processed, summary, api, workers=1)
    assert initial["changes"] == {"inserted": 5, "updated": 0, "removed": 0, "unchanged": 0}
    assert len(api.input) == 5
    api.input.clear()
    repeat = build_index(index, processed, summary, api, workers=1)
    assert repeat["embedding"]["requests"] == 0
    assert repeat["build"]["generation"] == initial["build"]["generation"]
    assert not api.input

    units[0]["blocks"][0]["text"] += "另外设置预检分诊。"
    write_rows(path, units[:-1])
    api.fail_embedding = True
    with pytest.raises(ModelError, match="simulated"):
        build_index(index, processed, summary, api, workers=1)
    with closing(open_index(index)) as db:
        assert active_manifest(db) == initial["build"]
        assert db.execute("SELECT count(*) FROM entries").fetchone()[0] == 5

    api.fail_embedding = False
    update = build_index(index, processed, summary, api, workers=1)
    assert update["embedding"]["new_embeddings"] == 1
    assert update["changes"] == {"inserted": 0, "updated": 1, "removed": 1, "unchanged": 3}
    assert search(index, "预检分诊", mode="bm25")["results"][0]["title"] == "5.1.1"
    assert all(hit["title"] != "5.1.3" for hit in search(index, "5.1.3", mode="bm25")["results"])


def test_search_pins_explicit_clause_and_retains_rerank_scores(tmp_path, corpus):
    processed, summary, *_ = corpus
    index = tmp_path / "index.sqlite3"
    api = FakeApi()
    build_index(index, processed, summary, api, workers=1)

    result = search(index, "ＧＢ 51039—2014 第 5. 1. 1 条和急诊诊室平面图", api)
    assert result["results"][0]["title"] == "5.1.1"
    assert result["results"][0]["exact_match"]
    drawing = next(hit for hit in result["results"] if hit["kind"] == "drawing")
    assert drawing["rerank_score"] == 0.99
    assert drawing["pages"] == [5]
    assert result["rerank_model"] == api.rerank_model

    clauses = search(index, "医院", api, mode="dense", normative=True)["results"]
    assert [hit["title"] for hit in clauses] == ["5.1.1"]
    assert search(index, "表 5.1.1", mode="bm25")["results"][0]["kind"] == "table"
    api.embedding_key = "other-config"
    with pytest.raises(ValueError, match="rebuild"):
        search(index, "医院", api)


def test_api_handles_unordered_indices_and_rejects_duplicates(monkeypatch):
    api = ApiYi("https://fixture.invalid/v1", "secret", "fixture-model")
    monkeypatch.setattr(ApiYi, "_post", lambda *args: {
        "model": "fixture-model", "data": [
            {"index": 1, "embedding": [0, 4]}, {"index": 0, "embedding": [3, 0]},
        ], "usage": {"total_tokens": 4},
    })
    vectors, tokens = api.embed(["测试A", "测试B"])
    assert vectors.tolist() == [[1, 0], [0, 1]]
    assert tokens == 4
    monkeypatch.setattr(ApiYi, "_post", lambda *args: {
        "results": [{"index": 0, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.1}],
    })
    with pytest.raises(ModelError, match="duplicated"):
        api.rerank("问题", ["相关", "无关"])


def test_rerank_preserves_strong_short_caption_match_in_top_five():
    shortlist = [
        {"id": str(rank), "exact_match": False, "rrf_score": 1 / rank}
        for rank in range(1, 17)
    ]
    model_ranks = [9, 14, 1, 15, 6, 2, 8, 11, 16, 3, 13, 5, 10, 7, 12, 4]
    scores = [1 - rank / 20 for rank in model_ranks]
    rerank_shortlist(shortlist, scores)
    assert [hit["id"] for hit in shortlist[:3]] == ["3", "6", "1"]
    assert shortlist[2]["rerank_score"] == scores[0]
