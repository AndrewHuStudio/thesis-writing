"""BM25, cosine similarity, reciprocal rank fusion, and optional APIYI reranking."""

import json
from collections import defaultdict
from contextlib import closing

import numpy as np

from .corpus import MAX_PART_BYTES
from .index import active_manifest, open_index
from .lexical import identifiers, match_expression, named_standards

KINDS = ("clause", "room", "section", "page_context", "table", "drawing")
SOURCE_TYPES = ("standards", "guidelines", "books", "papers")
MODES = ("bm25", "dense", "hybrid")
RRF_OFFSET = 60


def reciprocal_rank(rank):
    return 1 / (RRF_OFFSET + rank)


def rerank_shortlist(shortlist, scores):
    if len(scores) != len(shortlist):
        raise ValueError("Rerank score count does not match the shortlist")
    by_relevance = sorted(range(len(scores)), key=lambda position: (-scores[position], position))
    for rank, position in enumerate(by_relevance, 1):
        hit = shortlist[position]
        hit["rerank_score"] = scores[position]
        hit["ranking_score"] = reciprocal_rank(position + 1) + reciprocal_rank(rank)
    shortlist.sort(key=lambda hit: (-hit["exact_match"], -hit["ranking_score"], -hit["rrf_score"], hit["id"]))


class EmbeddingIndexMismatch(ValueError):
    """The configured query model cannot use the published vectors."""


def filter_entries(kind, source, normative, source_type, edition, identifier):
    predicates = []
    params = []
    if kind:
        predicates.append("e.kind=?")
        params.append(kind)
    if source:
        predicates.append("e.source=?")
        params.append(source)
    if source_type:
        predicates.append("e.source LIKE ?")
        params.append(source_type + "/%")
    if edition:
        predicates.append("json_extract(e.meta, '$.source.edition.label')=?")
        params.append(edition)
    if normative:
        predicates.append("e.normative=1")
    if identifier:
        keys = {code for code in identifiers(identifier) if not code.startswith("s")}
        if any(code.startswith("t") for code in keys):
            keys = {code for code in keys if code.startswith("t")}
        keys.update(named_standards(identifier))
        if not keys:
            raise ValueError("Use a standard, clause, table or room identifier")
        predicates.append("e.rowid IN (SELECT rowid FROM keywords WHERE keywords MATCH ?)")
        params.append(" AND ".join(f'exact:"{code}"' for code in sorted(keys)))
    return "".join(" AND " + item for item in predicates), params


def keyword_rank(db, query, cut, filters, params):
    expression = match_expression(query)
    if not expression:
        return {}
    rows = db.execute(
        "SELECT e.id, -bm25(keywords, 3.0, 1.0, 6.0) AS score "
        "FROM keywords JOIN entries e ON e.rowid=keywords.rowid WHERE keywords MATCH ?" + filters
        + " ORDER BY score DESC, e.id LIMIT ?", [expression, *params, cut],
    )
    return {row["id"]: row["score"] for row in rows}


def dense_rank(db, key, query_vector, dimensions, filters, params):
    rows = db.execute(
        "SELECT e.id, p.ordinal, v.embedding FROM parts p JOIN entries e ON e.id=p.entry_id "
        "LEFT JOIN vectors v ON p.text_hash=v.text_hash AND v.embedding_key=? WHERE 1=1" + filters,
        [key, *params],
    ).fetchall()
    if not rows:
        return {}
    if any(row["embedding"] is None or len(row["embedding"]) != dimensions * 4 for row in rows):
        raise EmbeddingIndexMismatch("Active retrieval index contains a missing or incompatible vector")
    matrix = np.frombuffer(b"".join(row["embedding"] for row in rows), dtype="<f4").reshape(-1, dimensions)
    scores = matrix @ query_vector
    best = {}
    for row, score in zip(rows, scores, strict=True):
        candidate = (float(score), -row["ordinal"])
        if row["id"] not in best or candidate > best[row["id"]]:
            best[row["id"]] = candidate
    return best


def exact_match(query_ids, query_standards, kind, entry_ids):
    if query_standards and not set(query_standards).issubset(entry_ids):
        return False
    if any(code.startswith("t") for code in query_ids):
        prefix = "t" if kind == "table" else ""
    else:
        prefix = {"clause": "n", "room": "r"}.get(kind, "")
    return bool(prefix and any(code.startswith(prefix) for code in query_ids & entry_ids))


def search(db_path, query, api=None, *, kind=None, source=None, normative=False,
           source_type=None, edition=None, identifier=None, mode="hybrid", limit=5, rerank=True):
    query = query.strip()
    if not query or len(query.encode("utf-8")) > MAX_PART_BYTES:
        raise ValueError(f"Search query must contain between 1 and {MAX_PART_BYTES} UTF-8 bytes")
    if mode not in MODES or (kind and kind not in KINDS) or not 1 <= limit <= 30:
        raise ValueError("Choose a supported search mode, kind, and result limit between 1 and 30")
    if source_type and source_type not in SOURCE_TYPES:
        raise ValueError("Choose a supported source type")
    if mode != "bm25" and api is None:
        raise ValueError("An embedding client is required for semantic retrieval")
    where, params = filter_entries(kind, source, normative, source_type, edition, identifier)
    cut = max(48, limit * 4)
    tokens = {}
    with closing(open_index(db_path)) as db:
        db.execute("BEGIN")
        build = active_manifest(db)
        keyword_query = f"{query} {identifier}" if identifier else query
        keyword = keyword_rank(db, keyword_query, cut, where, params) if mode != "dense" else {}
        dense = {}
        candidates = db.execute("SELECT 1 FROM entries e WHERE 1=1" + where + " LIMIT 1", params).fetchone()
        if mode != "bm25" and candidates:
            if build["embedding_key"] != api.embedding_key:
                raise EmbeddingIndexMismatch("Embedding configuration differs from the index; rebuild before searching")
            vectors, tokens["embedding"] = api.embed([query])
            dimensions = build["dimensions"]
            if vectors.shape != (1, dimensions):
                raise EmbeddingIndexMismatch("Query embedding dimension differs from the published index")
            dense = dense_rank(db, api.embedding_key, vectors[0], dimensions, where, params)

        reciprocal = defaultdict(float)
        for ranked in (keyword, sorted(dense, key=lambda key: (-dense[key][0], key))[:cut]):
            for rank, key in enumerate(ranked, 1):
                reciprocal[key] += reciprocal_rank(rank)
        query_ids = identifiers(query)
        query_standards = named_standards(query)
        shortlist = []
        for key, rrf_score in reciprocal.items():
            entry = db.execute(
                "SELECT e.id, e.kind, e.title, e.meta, k.exact FROM entries e "
                "JOIN keywords k ON k.rowid=e.rowid WHERE e.id=?", (key,),
            ).fetchone()
            score, inverse_ordinal = dense.get(key, (None, 0))
            priority = mode != "dense" and exact_match(
                query_ids, query_standards, entry["kind"], set(entry["exact"].split()),
            )
            shortlist.append({
                "id": key, "kind": entry["kind"], "title": entry["title"], "exact_match": priority,
                "bm25_score": keyword.get(key), "cosine_score": score, "rrf_score": rrf_score,
                "ordinal": -inverse_ordinal, "meta": entry["meta"],
            })
        shortlist.sort(key=lambda hit: (-hit["exact_match"], -hit["rrf_score"], hit["id"]))
        should_rerank = mode == "hybrid" and rerank and len(shortlist) > 1
        shortlist = shortlist[:max(limit, 16) if should_rerank else limit]
        for hit in shortlist:
            part = db.execute("SELECT text FROM parts WHERE entry_id=? AND ordinal=?",
                              (hit["id"], hit.pop("ordinal"))).fetchone()
            hit["passage"] = part["text"]

    if should_rerank:
        scores, tokens["rerank"] = api.rerank(query, [hit["passage"] for hit in shortlist])
        rerank_shortlist(shortlist, scores)
    results = shortlist[:limit]
    for hit in results:
        metadata = json.loads(hit.pop("meta"))
        targets = metadata.get("target_evidence_ids")
        hit["pages"] = sorted({e["page"] for e in metadata["evidence"] if not targets or e.get("id") in targets})
        hit.update(metadata)
    return {
        "generation": build["generation"], "mode": mode, "embedding_model": build["embedding_model"],
        "rerank_model": api.rerank_model if should_rerank else None, "reported_tokens": tokens, "results": results,
    }
