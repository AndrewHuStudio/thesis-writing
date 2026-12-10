"""Replay the county brief revision and source lookups without a model client."""

import argparse
from functools import partial
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from core.artifacts import validate_value
from core.store import Store
from experiments.backend_execution_audit import checkpoint_index
from experiments.joint_stability_audit import independent_areas, read_stage
from knowledge.service import KnowledgeService
from tools.brief_areas import read_brief_areas_tool
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF, brief_evidence_rows
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, DRAFT, DRAFT_KEY, PUBLISH_BRIEF, UPDATE_BRIEF_DRAFT
from tools.knowledge_evidence import reference_key, with_knowledge_validation
from tools.professional_knowledge import knowledge_tools


def replay_lookups(source, service, brief):
    lookup, evidence = knowledge_tools(service)
    history = json.loads((source / "county" / "knowledge-repro.json").read_text("utf-8"))
    query = next(row["arguments"] for row in history if row["tool"] == lookup.name)
    malformed = next(row["arguments"] for row in history if row["tool"] == evidence.name)
    found = lookup.run(query | {"lexical_only": True})
    assert found["retrieval_mode"] == "bm25"
    assert found["results"][0]["record_id"] == malformed["record_id"]
    rejected = evidence.run(malformed)
    assert rejected["reason"] == "page_or_region_not_linked_to_record"
    retry = evidence.run(rejected["retry_arguments"])
    assert retry["evidence_references"]
    references = {}
    for row in brief_evidence_rows(brief):
        for entry in row.get("knowledge_evidence", ()):
            reference = entry["reference"]
            located = evidence.run(reference)
            assert any(item["reference"] == reference and entry["support"] in item["available_support"]
                       for item in located["evidence_references"])
            references[reference_key(reference)] = reference
    return {"retrieval_mode": found["retrieval_mode"], "index_generation": found["index_generation"],
            "top_match": found["results"][0]["title"], "bad_locator": rejected["reason"],
            "retry_location_count": len(retry["evidence_references"]), "verified_references": list(references.values())}


def replay_revision(source, target, service):
    folder = source / "county-evidence-recovered"
    calls, _ = checkpoint_index(folder)
    _, events = read_stage(folder / "04-finish-evidence-review")
    stages = (CREATE_BRIEF_DRAFT, UPDATE_BRIEF_DRAFT, PUBLISH_BRIEF)
    published = with_knowledge_validation(DESIGN_BRIEF, BRIEF_KEY, brief_evidence_rows, service)
    store = Store(target)
    source_db = folder / "project.sqlite3"
    with sqlite3.connect(source_db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        historical, = conn.execute(
            "select value from artifact_revisions where key = ? and revision = 4", [BRIEF_KEY]
        ).fetchone()
        original = json.loads(historical)
        for key in ("project", BRIEF_KEY, DRAFT_KEY):
            for revision, value in conn.execute(
                "select revision, value from artifact_revisions where key = ? and revision <= 3 order by revision",
                [key],
            ):
                store.commit(f"baseline-{key}-{revision}", key=key, expected_revision=revision - 1,
                             value=json.loads(value))
    _, before = store.read([BRIEF_KEY])[BRIEF_KEY]
    publications = []
    for tool in stages:
        event, = [item["receipt"] for item in events if item["receipt"]["tool"] == tool.name and item["receipt"]["ok"]]
        args = calls[event["call_id"]]
        key = tool.publishes
        artifact = DRAFT if key == DRAFT_KEY else published
        version = store.publish(event["call_id"], key=key, expected_revision=args["expected_revision"],
                                request=json.dumps(args, sort_keys=True), produce=partial(tool.run, args),
                                validate=partial(validate_value, key, artifact), dependencies=artifact.dependencies)
        publications.append({"tool": tool.name, "revision": version})
    revision, brief = store.read([BRIEF_KEY])[BRIEF_KEY]
    area_args = next(calls[event["receipt"]["call_id"]] for event in events
                     if event["agent"] == "lead" and event["receipt"]["tool"] == "read_design_brief_areas"
                     and event["receipt"]["data"]["artifact"]["revision"] == revision)
    handoff = read_brief_areas_tool(store).run(area_args)
    assert revision == 4
    assert handoff["evidence_reference_count"] == 7
    assert handoff["area_statistics"]["net_m2"] == independent_areas(brief)["net_m2"] == 1567
    assert brief["rooms"] == before["rooms"] == original["rooms"]
    assert brief | {"requirements": original["requirements"]} == original
    assert [{key: value for key, value in row.items() if key != "knowledge_evidence"}
            for row in brief["requirements"]] == [
        {key: value for key, value in row.items() if key != "knowledge_evidence"} for row in original["requirements"]]
    assert [row.get("knowledge_evidence", []) for row in before["requirements"]] == [
        row.get("knowledge_evidence", []) for row in brief["requirements"]]
    return {"publications": publications, "lead_receipt": handoff, "independent_areas": independent_areas(brief),
            "evidence_by_requirement": {row["id"]: len(row["knowledge_evidence"])
                                        for row in brief["requirements"] if row.get("knowledge_evidence")},
            "knowledge": replay_lookups(source, service, brief)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        report = replay_revision(args.source, Path(temp) / "replay.sqlite3", KnowledgeService())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
