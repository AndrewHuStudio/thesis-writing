import json

import pytest

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from knowledge.retrieval.api import ApiYi
from knowledge.retrieval.index import build_index
from knowledge.service import KnowledgeService
from test_knowledge_retrieval import FakeApi, corpus, write_rows
from tools.professional_knowledge import READ_KNOWLEDGE_EVIDENCE, SEARCH_KNOWLEDGE, knowledge_tools


@pytest.fixture
def service(tmp_path, corpus, monkeypatch):
    processed, summary, inventory_file, inventory, _, units = corpus
    entry = next(iter(inventory["documents"].values()))
    units_path = f'chunks/hospital/{entry["source"]["sha256"]}/build/units.jsonl'
    entry["products"]["chunks"] = units_path
    inventory_file.write_text(json.dumps(inventory, ensure_ascii=False), encoding="utf-8")
    drawing = units[0]["blocks"][-1]
    drawing["evidence"]["crop"] = {"path": "detail.png"}
    (processed / "detail.png").touch()
    write_rows(processed / units_path, units)
    db_path = tmp_path / "knowledge.sqlite3"
    api = FakeApi()
    build_index(db_path, processed, summary, api, workers=1)
    api.input.clear()
    monkeypatch.setattr(ApiYi, "from_env", classmethod(lambda cls: api))
    return KnowledgeService(db_path, processed), api


def test_search_returns_scoped_source_and_original_clause(service):
    knowledge, api = service
    result = knowledge.search("感染疾病门诊如何设置入口？", kind="clause", source_type="standards",
                              edition="GB 51039-2014（2024年版）", identifier="GB 51039-2014 5.1.1",
                              normative=True)
    assert result["retrieval_mode"] == "hybrid"
    assert len(result["results"]) == 1
    hit = result["results"][0]
    assert hit["kind"] == "clause"
    assert hit["source"]["version_sha256"] == "d" * 64
    assert hit["source"]["original_pdf"]["available"]
    assert hit["reliability"]["normative_clause"]
    receipt = knowledge.read_evidence(hit["record_id"], page=5, evidence_id="e-u1",
                                      index_generation=result["index_generation"])
    assert receipt["source_excerpts"][0]["text"] == "感染疾病门诊应设置独立出入口。"
    assert receipt["source_excerpts"][0]["origin"] == "source_transcription"
    assert len(api.input) == 1


def test_read_drawing_returns_linked_image_and_labeled_visual_facts(service):
    knowledge, _ = service
    result = knowledge.search("急诊诊室平面图", kind="drawing")
    hit = result["results"][0]
    receipt = knowledge.read_evidence(hit["record_id"], evidence_id="e-drawing")
    assert receipt["status"] == "ok"
    assert receipt["locations"][0]["crop"]["available"]
    assert receipt["source_excerpts"][0]["captions"] == ["急诊诊室平面图"]
    assert receipt["visual_observations"][0]["statement"] == "急诊诊室设置两个入口。"
    assert receipt["reliability"]["visual_enhancement"]["verification"] == "unverified_model_observations"
    assert knowledge.read_evidence(hit["record_id"], page=500)["status"] == "no_match"
    assert knowledge.read_evidence(hit["record_id"], index_generation="e" * 64)["status"] == "stale_reference"
    assert knowledge.read_evidence("../detail.png")["status"] == "no_match"


@pytest.mark.parametrize("filters", [
    {"identifier": "99.99.99"},
    {"edition": "GB 51039-2014（2014年版）"},
    {"source_type": "books"},
])
def test_missing_reference_edition_or_source_does_not_return_nearest_clause(service, filters):
    knowledge, api = service
    result = knowledge.search("感染疾病门诊的入口要求", kind="clause", **filters)
    assert result["status"] == "no_match"
    assert result["results"] == []
    assert not api.input


def test_embedding_outage_falls_back_and_missing_index_is_reported(service, tmp_path):
    knowledge, api = service
    api.fail_embedding = True
    result = knowledge.search("感染疾病门诊的入口要求", identifier="5.1.1", kind="clause")
    assert result["status"] == "ok"
    assert result["retrieval_mode"] == "bm25"
    assert result["warnings"] == ["semantic_retrieval_unavailable"]
    assert result["results"][0]["title"] == "5.1.1"
    absent = KnowledgeService(tmp_path / "missing.sqlite3", knowledge.processed_root)
    assert absent.search("诊室")["status"] == "unavailable"
    assert absent.read_evidence("../missing.png")["status"] == "unavailable"
    assert not absent.index_path.exists()


def test_only_analyst_receives_read_only_knowledge_tools(service):
    knowledge, _ = service
    search_tool, evidence_tool = knowledge_tools(knowledge)
    granted = {SEARCH_KNOWLEDGE, READ_KNOWLEDGE_EVIDENCE}
    assert {search_tool.name, evidence_tool.name} == granted
    assert granted <= set(ANALYST.tools)
    assert granted <= set(TOPOLOGY.tools)
    assert not any(granted.intersection(role.tools) for role in (LEAD, LAYOUT, REVIEWER))
    assert search_tool.publishes is None and evidence_tool.publishes is None
    data = search_tool.run({"query": "双入口急诊诊室", "kind": "drawing"})
    hit = data["results"][0]
    evidence = evidence_tool.run({"record_id": hit["record_id"], "page": 5})
    assert json.loads(json.dumps(evidence))["locations"][0]["evidence_id"] == "e-drawing"
