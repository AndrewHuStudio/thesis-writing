"""Atomic SQLite publication of a searchable corpus, with a reusable vector cache."""

import hashlib
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timezone
from itertools import batched
import json
from pathlib import Path

from filelock import FileLock

from .api import APP
from .corpus import digest, encode, load_corpus
from .lexical import terms, identifiers

DEFAULT_DB = APP / "knowledge/indexes/retrieval.sqlite3"
DEFAULT_PROCESSED = APP / "knowledge/processed"
DEFAULT_VISION = APP / "workspace/acceptance/vision-bulk-continuation-20261206/final-summary.json"
SCHEMA = 1


class IndexUnavailable(ValueError):
    """The selected database has no compatible published index."""


DDL = """
CREATE TABLE IF NOT EXISTS builds (
  generation TEXT PRIMARY KEY, manifest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS active (
  slot INTEGER PRIMARY KEY CHECK(slot = 1), generation TEXT NOT NULL REFERENCES builds(generation)
);
CREATE TABLE IF NOT EXISTS entries (
  id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, kind TEXT NOT NULL,
  source TEXT NOT NULL, normative INTEGER NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL,
  meta TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS parts (
  entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL, text_hash TEXT NOT NULL, text TEXT NOT NULL,
  PRIMARY KEY (entry_id, ordinal)
);
CREATE TABLE IF NOT EXISTS vectors (
  embedding_key TEXT NOT NULL, text_hash TEXT NOT NULL, embedding BLOB NOT NULL,
  PRIMARY KEY (embedding_key, text_hash)
);
CREATE VIRTUAL TABLE IF NOT EXISTS keywords USING fts5(title, content, exact);
"""


def open_index(path, *, write=False):
    path = Path(path).resolve()
    database = sqlite3.connect(str(path) if write else path.as_uri() + "?mode=ro", uri=not write)
    database.row_factory = sqlite3.Row
    try:
        version = database.execute("PRAGMA user_version").fetchone()[0]
        if write and version == 0:
            database.execute("PRAGMA journal_mode=WAL")
            database.executescript(f"BEGIN; {DDL} PRAGMA user_version={SCHEMA}; COMMIT;")
        elif version != SCHEMA:
            raise IndexUnavailable(f"Unsupported retrieval index schema {version} in {path}")
        database.execute("PRAGMA foreign_keys=ON")
    except BaseException:
        database.close()
        raise
    return database


def active_manifest(db):
    row = db.execute("SELECT manifest FROM builds JOIN active USING (generation)").fetchone()
    if row is None:
        raise IndexUnavailable("No retrieval index build has been published")
    return json.loads(row["manifest"])


def source_fingerprints(processed, vision_summary):
    return {
        "inventory_sha256": hashlib.sha256((processed / "metadata/inventory.json").read_bytes()).hexdigest(),
        "vision_manifest_sha256": hashlib.sha256(vision_summary.read_bytes()).hexdigest(),
    }


def cache_embeddings(db, api, texts, batch_size, workers, progress):
    key = api.embedding_key
    lengths = {row["text_hash"]: row["size"] for row in db.execute(
        "SELECT text_hash, length(embedding) AS size FROM vectors WHERE embedding_key=?", (key,)
    )}
    sizes = {lengths[h] for h in texts.keys() & lengths.keys()}
    if any(size <= 0 or size % 4 for size in sizes) or len(sizes) > 1:
        raise ValueError("Cached vectors contain inconsistent dimensions")
    size = next(iter(sizes), None)
    missing = [h for h in texts if h not in lengths]
    requests, tokens, unknown_usage = 0, 0, 0
    batches = batched(missing, batch_size)
    if progress:
        progress(0, len(missing))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        completed = 0
        for window in batched(batches, workers):
            futures = {pool.submit(api.embed, [texts[h] for h in batch]): batch for batch in window}
            failure = None
            for future in as_completed(futures):
                if error := future.exception():
                    failure = failure or error
                    continue
                batch = futures[future]
                vectors, usage = future.result()
                if len(vectors) != len(batch):
                    raise ValueError("Embedding batch size does not match the request")
                received = vectors.shape[1] * 4
                if size is not None and received != size:
                    raise ValueError(f"Embedding service dimension changed from {size // 4} to {received // 4}")
                size = received
                with db:
                    db.executemany("INSERT INTO vectors VALUES (?, ?, ?)", [
                        (key, h, vector.astype("<f4", copy=False).tobytes())
                        for h, vector in zip(batch, vectors, strict=True)
                    ])
                requests += 1
                tokens += usage or 0
                unknown_usage += usage is None
                completed += len(batch)
                if progress:
                    progress(completed, len(missing))
            if failure is not None:
                raise failure
    if size is None:
        raise ValueError("No embeddings are available to publish")
    return {
        "dimensions": size // 4, "new_embeddings": len(missing),
        "reused_embeddings": len(texts) - len(missing),
        "requests": requests, "reported_tokens": tokens, "requests_without_usage": unknown_usage,
    }


def publish(db, records, parts, fingerprints, manifest):
    old = {row["id"]: row for row in db.execute("SELECT id, rowid, fingerprint FROM entries")}
    removed = old.keys() - records.keys()
    changed = [key for key, fingerprint in fingerprints.items()
               if key not in old or old[key]["fingerprint"] != fingerprint]
    generation = manifest["generation"]
    with db:
        for key in sorted(removed | (old.keys() & set(changed))):
            db.execute("DELETE FROM keywords WHERE rowid=?", (old[key]["rowid"],))
            db.execute("DELETE FROM entries WHERE id=?", (key,))
        for key in changed:
            r = records[key]
            rowid = db.execute(
                "INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (key, fingerprints[key], r.kind, r.meta["source"]["path"],
                 r.meta["normative"], r.title, r.text, encode(r.meta)),
            ).lastrowid
            edition = r.meta["source"]["edition"].get("label") or ""
            header = f"{Path(r.meta['source']['path']).stem} {edition}"
            ids = identifiers(r.title) | identifiers(edition)
            for identifier in r.meta["identifiers"]:
                ids.update(identifiers(identifier))
            db.execute("INSERT INTO keywords(rowid, title, content, exact) VALUES (?, ?, ?, ?)",
                       (rowid, " ".join(terms(f"{r.title} {header}")),
                        " ".join(terms(r.text)), " ".join(sorted(ids))))
            db.executemany("INSERT INTO parts VALUES (?, ?, ?, ?)",
                           ((key, ordinal, h, text) for ordinal, (h, text) in enumerate(parts[key])))
        db.execute("INSERT OR IGNORE INTO builds VALUES (?, ?)", (generation, encode(manifest)))
        db.execute("INSERT INTO active VALUES (1, ?) ON CONFLICT(slot) DO UPDATE SET generation=excluded.generation",
                   (generation,))
    return {"inserted": len(set(changed) - old.keys()), "updated": len(set(changed) & old.keys()),
            "removed": len(removed), "unchanged": len(records) - len(changed)}


def build_index(db_path, processed, vision_summary, api, *, batch_size=24, workers=4, progress=None):
    if not 1 <= batch_size <= 32 or not 1 <= workers <= 8:
        raise ValueError("Choose a batch size between 1 and 32 and between 1 and 8 workers")
    db_path = Path(db_path).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(db_path) + ".lock", timeout=1), closing(open_index(db_path, write=True)) as db:
        records, corpus = load_corpus(processed, vision_summary)
        parts, fingerprints = {}, {}
        texts = {}
        for key, record in records.items():
            embeddings = {}
            for part in record.parts():
                embeddings.setdefault(digest(part), part)
            if not embeddings:
                raise ValueError(f"No searchable text for {key}")
            parts[key] = list(embeddings.items())
            texts.update(embeddings)
            fingerprints[key] = digest(encode([SCHEMA, record.kind, record.title, record.text, record.meta,
                                               list(embeddings)]))
        counts = cache_embeddings(db, api, texts, batch_size, workers, progress)
        if any(corpus[name] != sha for name, sha in source_fingerprints(processed, vision_summary).items()):
            raise ValueError("Corpus manifests changed during embedding; rerun to reuse the cached batches")
        manifest = {
            "schema": SCHEMA, "embedding_model": api.embedding_model, "embedding_key": api.embedding_key,
            "dimensions": counts["dimensions"], "records": len(records),
            "parts": sum(map(len, parts.values())), "unique_vectors": len(texts),
            "kinds": dict(Counter(r.kind for r in records.values())),
            "approved_visual": dict(Counter(r.kind for r in records.values() if r.meta.get("vision"))),
            "normative_records": sum(r.meta["normative"] for r in records.values()),
            "records_sha256": digest(encode(fingerprints)), **corpus,
        }
        manifest["generation"] = digest(encode(manifest))
        manifest["published_utc"] = datetime.now(timezone.utc).isoformat()
        changes = publish(db, records, parts, fingerprints, manifest)
        return {"build": active_manifest(db), "changes": changes, "embedding": counts}
