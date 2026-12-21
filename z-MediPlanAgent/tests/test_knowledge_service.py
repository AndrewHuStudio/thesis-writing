import json
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langsmith import tracing_context

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.topology import TOPOLOGY
from core.model import decode
from core.runtime import parse
from core.store import Store
from knowledge.retrieval.api import ApiYi
from knowledge.retrieval.index import build_index
from knowledge.service import KnowledgeService
from mediplan import graph_config, mediplan
from test_knowledge_retrieval import FakeApi, corpus, write_rows
from test_requirements import create, delegate as analyst, example_brief, publish
from test_runtime import ScriptedModel, call, finish, reply
from test_spatial_topology import delegate as topology, example_topology, publication
from tools.design_brief import BRIEF_KEY
from tools.design_brief_draft import apply_patch
from tools.professional_knowledge import READ_KNOWLEDGE_EVIDENCE, SEARCH_KNOWLEDGE, knowledge_tools
from tools.spatial_topology import TOPOLOGY_KEY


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
    assert not any(granted.intersection(role.tools) for role in (LEAD, LAYOUT))
    assert search_tool.publishes is None and evidence_tool.publishes is None
    data = search_tool.run({"query": "双入口急诊诊室", "kind": "drawing"})
    hit = data["results"][0]
    evidence = evidence_tool.run({"record_id": hit["record_id"], "page": 5})
    assert json.loads(json.dumps(evidence))["locations"][0]["evidence_id"] == "e-drawing"


def fixture_reference(knowledge):
    found = knowledge.search("感染疾病门诊入口", kind="clause", identifier="5.1.1")
    return {"record_id": found["results"][0]["record_id"], "version_sha256": "d" * 64,
            "page": 5, "evidence_id": "e-u1"}


def test_first_evidence_read_recovers_from_an_unlinked_unit_identifier(service):
    knowledge, _ = service
    _, tool = knowledge_tools(knowledge)
    reference = fixture_reference(knowledge)
    failed = tool.run(reference | {"evidence_id": "u1"})
    assert failed["status"] == "no_match"
    assert failed["reason"] == "page_or_region_not_linked_to_record"
    args = parse(tool.parameters, call(tool.name, failed["retry_arguments"]))
    recovered = tool.run(args)
    assert recovered["status"] in {"ok", "partial"}
    assert any(item["text"] == "感染疾病门诊应设置独立出入口。"
               for item in recovered["source_excerpts"])
    assert any(item["reference"] == reference and "source_excerpt" in item["available_support"]
               for item in recovered["evidence_references"])


def test_lexical_lookup_does_not_construct_semantic_client(service, monkeypatch):
    knowledge, _ = service
    reference = fixture_reference(knowledge)

    def unexpected_client():
        raise AssertionError("A lexical lookup must not initialize a semantic client")

    monkeypatch.setattr("knowledge.service.service.ApiYi.from_env", unexpected_client)
    lookup, evidence = knowledge_tools(knowledge)
    args = {"query": "5.1.1", "kind": "clause", "strict_reference": True, "lexical_only": True}
    result = lookup.run(parse(lookup.parameters, call(lookup.name, args)))
    assert result["retrieval_mode"] == "bm25"
    assert result["results"][0]["record_id"] == reference["record_id"]
    assert evidence.run(reference)["evidence_references"][0]["reference"] == reference


def run_graph(store, model, knowledge, task_type, operation, **options):
    config = graph_config(str(uuid4()))
    with tracing_context(enabled=False):
        graph = mediplan(model, store, checkpointer=InMemorySaver(), knowledge_service=knowledge, **options)
        events = list(graph.stream({"goal": "Synthetic knowledge handoff probe", "task_type": task_type,
                                    "task_scope": {"operation": operation}}, config,
                                   version="v1", stream_mode="custom", subgraphs=True))
    return graph.get_state(config).values, [event for _, event in events]


def test_topology_reuses_applied_finding_from_the_published_brief(service, tmp_path):
    knowledge, api = service
    store = Store(tmp_path / "project.sqlite3")
    reference = fixture_reference(knowledge)
    entry = {"reference": reference, "support": "source_excerpt", "finding": "适用门诊需要独立的入口组织",
             "application": "本次先保留独立入口接口供拓扑比选", "limitations": "本合成用例未确认项目的最终适用范围"}
    brief = example_brief()
    brief["requirements"] = [{"id": "entry", "kind": "access", "priority": "preferred", "status": "inferred",
                              "description": "预留入口接口", "basis": "规范研究", "entity_ids": [],
                              "knowledge_evidence": [entry]}]
    brief["relationships"][0]["knowledge_evidence"] = [entry]
    api.input.clear()

    state, _ = run_graph(store, ScriptedModel(analyst("draft"), reply(call(READ_KNOWLEDGE_EVIDENCE, reference)),
                         create(0, 0, brief), publish(0, 1), finish(), finish()), knowledge, "requirements", "draft")
    assert state["status"] == "completed"
    assert store.read([BRIEF_KEY])[BRIEF_KEY] == (1, brief)

    patch = example_topology()
    patch["constraints"] = []
    patch["basis"] = [patch["basis"][0] | {"kind": "brief_requirement", "reference": "entry",
                                          "statement": "沿用入口预留判断", "knowledge_evidence": [entry]}]
    for row in patch["relations"]:
        row["basis_ids"] = ["decision"]

    def reread(_):
        last = decode(model.requests[-1][0][-1]["content"])["data"]
        adopted, = last["items"][0]["value"]["knowledge_evidence"]
        assert adopted == entry
        return reply(call(READ_KNOWLEDGE_EVIDENCE, adopted["reference"]))

    model = ScriptedModel(topology("design"), reply(call("read_artifact", {"key": BRIEF_KEY, "revision": 1,
                                         "path": ["requirements"]})), reread, publication(0, 1, patch), finish(), finish())
    state, events = run_graph(store, model, knowledge, "topology", "design")
    assert state["status"] == "completed"
    readback, = [row["receipt"]["data"] for row in events if row.get("receipt", {}).get("tool") == READ_KNOWLEDGE_EVIDENCE]
    assert readback["evidence_references"] == [{"reference": reference, "available_support": ["source_excerpt"]}]
    assert store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][1]["basis"][0]["knowledge_evidence"] == [entry]
    assert not api.input
    edited = apply_patch(brief, {"requirements": [{"id": "entry", "description": "调整入口布置"}]})
    assert "knowledge_evidence" not in edited["requirements"][0]
    assert edited["relationships"][0]["knowledge_evidence"] == [entry]


def test_basis_revision_preserves_evidence_in_current_lead_receipt(service, tmp_path):
    knowledge, _ = service
    store = Store(tmp_path / "project.sqlite3")
    entry = {"reference": fixture_reference(knowledge), "support": "source_excerpt",
             "finding": "Separate entrance", "application": "Reserve an entrance",
             "limitations": "Confirm operation scope"}
    brief = example_brief()
    brief["relationships"][0]["knowledge_evidence"] = [entry]
    brief["rooms"][0]["unit_net_m2"]["knowledge_evidence"] = [entry]
    brief["site"]["site_m2"]["knowledge_evidence"] = [entry]
    store.seed({BRIEF_KEY: brief})
    link = brief["relationships"][0]
    patch = {
        "relationships": [{key: link[key] for key in ("from_id", "to_id", "relation")} | {"basis": "Reworded basis"}],
        "rooms": [{"id": brief["rooms"][0]["id"],
                   "unit_net_m2": {key: brief["rooms"][0]["unit_net_m2"][key] for key in ("value", "status")}
                   | {"basis": "Reworded area basis"}}],
        "site": {"site_m2": {key: brief["site"]["site_m2"][key] for key in ("value", "status")}
                 | {"basis": "Reworded site basis"}},
    }
    state, events = run_graph(store, ScriptedModel(
        analyst("revise"), create(0, 1, patch), publish(1, 1), finish(),
        reply(call("read_design_brief_areas", {"revision": 2})), finish()), knowledge, "requirements", "revise")
    assert state["status"] == "completed"
    revision, formal = store.read([BRIEF_KEY])[BRIEF_KEY]
    assert revision == 2
    assert formal["relationships"][0]["knowledge_evidence"] == [entry]
    assert formal["rooms"][0]["unit_net_m2"]["knowledge_evidence"] == [entry]
    assert formal["site"]["site_m2"]["knowledge_evidence"] == [entry]
    data, = [row["receipt"]["data"] for row in events
             if row.get("receipt", {}).get("tool") == "read_design_brief_areas"]
    assert data["artifact"] == {"key": BRIEF_KEY, "revision": 2}
    assert data["evidence_reference_count"] == 3
    assert data["area_statistics"] == state["completion_result"]["area_statistics"]
    patch["relationships"][0]["knowledge_evidence"] = []
    patch["rooms"][0]["unit_net_m2"]["value"] += 1
    revised = apply_patch(formal, patch)
    assert revised["relationships"][0]["knowledge_evidence"] == []
    assert "knowledge_evidence" not in revised["rooms"][0]["unit_net_m2"]


def test_unresolvable_adoption_is_rejected_without_publishing(service, tmp_path):
    knowledge, _ = service
    store = Store(tmp_path / "project.sqlite3")
    mismatched = fixture_reference(knowledge) | {"version_sha256": "e" * 64}
    brief = example_brief()
    brief["relationships"][0]["knowledge_evidence"] = [
        {"reference": mismatched, "support": "source_excerpt", "finding": "入口条件",
         "application": "预留入口", "limitations": "合成测试"}]
    _, events = run_graph(store, ScriptedModel(analyst("draft"), create(0, 0, brief), publish(0, 1),
                          finish("blocked"), finish("blocked")), knowledge, "requirements", "draft")
    rejected, = [row["receipt"] for row in events if row.get("receipt", {}).get("tool") == "publish_design_brief"]
    assert rejected["error"]["code"] == "invalid_knowledge_evidence"
    assert knowledge.read_evidence(**mismatched)["status"] == "stale_reference"
    assert store.read([BRIEF_KEY])[BRIEF_KEY] == (0, None)


def test_successful_unadopted_read_is_locatable_on_resume_without_passing_source_text(service, tmp_path):
    knowledge, _ = service
    store = Store(tmp_path / "project.sqlite3")
    reference = fixture_reference(knowledge)

    def resume(_):
        receipt = decode(model.requests[-1][0][-1]["content"])["data"]
        assert receipt["status"] == "limit_reached"
        return reply(call("delegate", {"agent": "analyst", "assignment": "Continue reading",
                                       "resume_from": receipt["task_id"]}))

    def inspect_handoff(_):
        system = model.requests[-1][0][0]["content"]
        contract = decode(system.split("Current task completion standard: ", 1)[1])
        prior, = contract["handoff"]["prior_knowledge_reads"]
        assert prior["reference"] == reference
        assert "感染疾病门诊应设置独立出入口。" not in system
        assert "finding" not in prior
        return finish("blocked")

    model = ScriptedModel(analyst("draft"), reply(call(READ_KNOWLEDGE_EVIDENCE, reference)),
                          resume, inspect_handoff, finish("blocked"))
    run_graph(store, model, knowledge, "requirements", "draft", agent_step_budgets={"analyst": 1})
    assert store.read([BRIEF_KEY])[BRIEF_KEY] == (0, None)


def test_failed_draft_reassignment_carries_only_verified_source_pointers(service, tmp_path):
    from core.model import ModelError
    def assign(role, scope):
        return reply(call("delegate", dict(agent=role, assignment="编制任务书", task_scope=scope)))

    knowledge, _ = service
    store = Store(tmp_path / "retry.sqlite3")
    reference = fixture_reference(knowledge)
    scope = {"operation": "draft"}

    def check(_):
        system = model.requests[-1][0][0]["content"]
        handoff = decode(system.split("Current task completion standard: ", 1)[1])["handoff"]
        prior, = handoff["prior_knowledge_reads"]
        assert prior["reference"] == reference and "finding" not in prior
        assert "感染疾病门诊应设置独立出入口。" not in system
        assert "resume_from" not in handoff
        return finish("blocked")

    model = ScriptedModel(assign("analyst", scope), reply(call(READ_KNOWLEDGE_EVIDENCE, reference)),
                          ModelError("stream interrupted"), assign("analyst", scope), check, finish("blocked"))
    state, _ = run_graph(store, model, knowledge, "requirements", "draft")
    assert [r["status"] for r in state["continuations"].values()] == ["failed", "blocked"]
    assert not store.read([BRIEF_KEY])[BRIEF_KEY][0]
