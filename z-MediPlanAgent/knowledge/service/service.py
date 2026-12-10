"""Stable read-only interface for MediPlan's local knowledge index."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from ..retrieval.api import ApiYi, ModelError
from ..retrieval.index import DEFAULT_DB, DEFAULT_PROCESSED, IndexUnavailable, active_manifest, open_index
from ..retrieval.search import EmbeddingIndexMismatch, search
from .evidence import basis, excerpt, locators, read_record_evidence, source_reference, summary_locators


@dataclass(frozen=True)
class KnowledgeService:
    index_path: Path = DEFAULT_DB
    processed_root: Path = DEFAULT_PROCESSED

    def search(self, query, *, kind=None, source_type=None, source=None, edition=None,
               identifier=None, normative=False, limit=4, lexical_only=False):
        if not 1 <= limit <= 6:
            raise ValueError("Choose between one and six results")
        filters = {"kind": kind, "source_type": source_type, "source": source, "edition": edition, "identifier": identifier,
                   "normative": normative, "limit": limit}
        warnings = []
        try:
            if not lexical_only:
                try:
                    api = ApiYi.from_env()
                except ValueError:
                    warnings.append("semantic_configuration_unavailable")
                else:
                    try:
                        found = search(self.index_path, query, api, **filters)
                    except (ModelError, EmbeddingIndexMismatch):
                        warnings.append("semantic_retrieval_unavailable")
            if lexical_only or warnings:
                found = search(self.index_path, query, mode="bm25", **filters)
            root = self.processed_root.resolve()
            hits = [{
                "record_id": hit["id"], "title": hit["title"], "kind": hit["kind"],
                "content": excerpt(hit["passage"], 1400),
                "source": source_reference(root, hit["source"]), "pages": hit["pages"],
                "locations": summary_locators(root, hit), "unit_ids": hit["unit_ids"],
                "reliability": basis(hit),
                "match": {"exact_identifier": hit["exact_match"], "bm25": hit["bm25_score"],
                          "cosine": hit["cosine_score"], "rerank": hit.get("rerank_score")},
            } for hit in found["results"]]
        except (IndexUnavailable, OSError, sqlite3.Error):
            return {"status": "unavailable", "reason": "knowledge_index_or_evidence_unavailable", "results": []}
        return {"status": "ok" if hits else "no_match", "index_generation": found["generation"],
                "retrieval_mode": found["mode"], "warnings": warnings, "results": hits}

    def read_evidence(self, record_id, *, page=None, evidence_id=None, index_generation=None, version_sha256=None):
        try:
            with closing(open_index(self.index_path)) as db:
                db.execute("BEGIN")
                generation = active_manifest(db)["generation"]
                if index_generation and index_generation != generation:
                    return {"status": "stale_reference", "index_generation": generation}
                row = db.execute("SELECT kind, title, meta FROM entries WHERE id=?", (record_id,)).fetchone()
            if row is None:
                return {"status": "no_match", "reason": "record_not_in_active_index"}
            meta = json.loads(row["meta"])
            if version_sha256 and meta["source"]["version"] != version_sha256:
                return {"status": "stale_reference", "reason": "document_version_mismatch"}
            selected = locators(meta, page=page, evidence_id=evidence_id)
            if not selected:
                return {"status": "no_match", "reason": "page_or_region_not_linked_to_record"}
            evidence = read_record_evidence(self.processed_root.resolve(), meta, selected)
            return {"record_id": record_id, "kind": row["kind"], "title": row["title"],
                    "index_generation": generation, **evidence}
        except (IndexUnavailable, OSError, sqlite3.Error):
            return {"status": "unavailable", "reason": "knowledge_index_or_evidence_unavailable"}
