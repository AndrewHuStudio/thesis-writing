"""Local-only, version-bound reading of the existing professional index.

The independent library's default retrieval includes remote ranking. Open only
its published data here. Full records are for local verification, never tools'
model-visible messages. A pinned transcription does not establish applicability.
"""
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import file_digest
from pathlib import Path
import re
import sqlite3
from unicodedata import normalize

from infrastructure.data import Denied, decode, fingerprint, require
from services import knowledge, knowledge_facts


ROOT = knowledge.ROOT.parent
KINDS = ("clause", "room", "drawing", "table", "section", "page_context")
INDEX = "indexes/retrieval.sqlite3"


def _verified_path(source):
    sums = knowledge.asset(source, "SHA256SUMS").read_text(encoding="utf-8")
    expected = [line.split()[0] for line in sums.splitlines() if line.endswith("  " + INDEX)]
    require(len(expected) == 1, "invalid_index_manifest")
    path = knowledge.asset(source / "indexes", "retrieval.sqlite3")
    for suffix in ("-wal", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        require(not sidecar.exists() or sidecar.stat().st_size == 0, "unpublished_index")
    with path.open("rb") as file:
        require(file_digest(file, "sha256").hexdigest() == expected[0], "index_changed")
    return path


def _manifest(db, root):
    rows = db.execute("SELECT generation, manifest FROM active JOIN builds USING(generation)").fetchall()
    require(len(rows) == 1, "invalid_index_manifest")
    generation, raw = rows[0]
    build = decode(raw)
    inputs = {k: v for k, v in build.items() if k not in {"generation", "published_utc"}}
    require(build["schema"] == 1 and generation == build["generation"] == fingerprint(inputs),
            "invalid_index_manifest")
    with knowledge.asset(root / "source/processed/metadata", "inventory.json").open("rb") as inventory:
        require(file_digest(inventory, "sha256").hexdigest() == build["inventory_sha256"],
                "inventory_changed")
    records = dict(db.execute("SELECT id, fingerprint FROM entries"))
    require(len(records) == build["records"] and fingerprint(records) == build["records_sha256"],
            "index_changed")
    active = knowledge.catalog(root / "runtime")
    reports = {item["version"]: item for item in active}
    sources = {item["version"]: item for item in build["sources"]}
    require(len(reports) == len(active) == len(build["sources"]) and sources.keys() == reports.keys(),
            "catalog_mismatch")
    for version, item in reports.items():
        src = sources[version]
        require(item["document"] == Path(src["path"]).stem
                and item["transcription"] == src["build_signature"]
                and item["edition"] == (src["edition"]["label"] or "版次待核"),
                "catalog_mismatch")
    return generation, reports, sources


@contextmanager
def _library(root):
    try:
        root = Path(root).absolute()
        path = _verified_path(root / "source")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            yield db, *_manifest(db, root)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        raise Denied("knowledge_unavailable") from error


def _key(generation, row):
    return knowledge.evidence_id(generation, [row["id"], row["fingerprint"]])


def _local_record(db, generation, reports, sources, row, root, verified):
    meta = decode(row["meta"])
    source = meta["source"]
    version = source["version"]
    report = reports[version]
    require(source == sources[version] and row["source"] == source["path"], "wrong_version")
    if version not in verified:
        knowledge.records(report, root / "runtime")
        knowledge.verify_pdf(report, root / "runtime")
        verified.add(version)
    parts = [p[0] for p in db.execute("SELECT text_hash FROM parts WHERE entry_id=? ORDER BY ordinal",
                                      (row["id"],))]
    require(fingerprint([1, row["kind"], row["title"], row["text"], meta, parts]) == row["fingerprint"],
            "index_changed")
    evidence = meta["evidence"]
    # Figure/table records also carry nearby captions and model context.
    # Only the target regions identify the actual item and its page span.
    if row["kind"] in ("drawing", "table"):
        targets = set(meta["target_evidence_ids"])
        evidence = [item for item in evidence if item.get("id") in targets]
        require({item["id"] for item in evidence} == targets, "invalid_evidence")
    require(evidence and all(item["source_sha256"] == version
                             and item["document_id"] == source["document_id"]
                             and type(item["page"]) is int and 1 <= item["page"] <= report["pages"]
                             for item in evidence), "invalid_evidence")
    require(row["kind"] in KINDS and bool(row["text"].strip())
            and (row["kind"] != "clause" or meta["clause_status"] == "transcribed"), "invalid_evidence")
    return dict(id=_key(generation, row), version=version, generation=generation,
                document=report["document"], edition=report["edition"], title=row["title"],
                edition_status=source["edition"]["status"],
                pages=sorted({item["page"] for item in evidence}), kind=row["kind"],
                text=row["text"], scope=meta["scope"], normative=meta["normative"],
                clause_status=meta.get("clause_status"), visual_unverified=bool(meta.get("vision")))


def read(key: str, *, root=ROOT) -> dict:
    """Resolve only an exact record in this installation's active generation."""
    require(type(key) is str and re.fullmatch(knowledge.REFERENCE, key), "invalid_reference")
    with _library(root) as (db, generation, reports, sources):
        matches = [row["id"] for row in db.execute("SELECT id, fingerprint FROM entries")
                   if _key(generation, row) == key]
        require(len(matches) == 1, "evidence_withdrawn")
        row = db.execute("SELECT * FROM entries WHERE id=?", matches).fetchone()
        return _local_record(db, generation, reports, sources, row, Path(root).absolute(), set())


_NUMBER = re.compile(r"(?:第|表)?(\d{1,3}(?:\.\d{1,3})+[a-z]?)条?|r\d{7}")
_WORD = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+|[a-z0-9]+")
_STANDARD = re.compile(r"(?:gb|ws|jgj|db\d+)(?:/t)?\s*\d{2,6}(?:-\d{4})?(?:\s*\(\d{4}年版\))?")


def _query(query, kind):
    text = normalize("NFKC", query).lower().translate(str.maketrans("–—−", "---"))
    text = re.sub(r"(?<=\d)\s*[.·]\s*(?=\d)", ".", text)
    standards = _STANDARD.findall(text)
    require(len(standards) <= 1, "ambiguous_reference")
    edition = knowledge.normalized(standards[0]) if standards else ""
    text = _STANDARD.sub("", text)
    text = re.sub(r"(第|表)\s+(?=\d)", r"\1", text)
    text = re.sub(r"(?<=[\da-z])\s+条", "条", text)
    numbers = list(_NUMBER.finditer(text))
    require(len(numbers) <= 1, "ambiguous_reference")
    words = _WORD.findall(_NUMBER.sub("", text))
    number = ""
    if numbers:
        token = numbers[0]
        number = token[1] or token[0]
        implied = ("room" if number.startswith("r") else
                   "table" if token[0].startswith("表") or kind == "table" else "clause")
        if kind and kind != implied:
            return None
        kind = implied
    require(words or edition or number, "invalid_query")
    return kind, words, edition, number


def _ranked(db, sources, kind, words, edition, number):
    labels = {knowledge.normalized(Path(s["path"]).stem): s["path"] for s in sources.values()}
    named = {labels[word] for word in words if word in labels}
    require(len(named) <= 1, "ambiguous_reference")
    words = [word for word in words if word not in labels]

    # The existing FTS5 index stores CJK unigrams and bigrams. Require all
    # query terms; verify the contiguous spellings after candidate retrieval.
    tokens = []
    for word in words:
        if len(word) == 1 or word.isascii():
            tokens.append(word)
        else:
            tokens.extend(word[i:i+2] for i in range(len(word)-1))
    filters, params = [], []
    if kind:
        filters.append("e.kind=?")
        params.append(kind)
    if named:
        filters.append("e.source=?")
        params.append(next(iter(named)))
    if tokens:
        filters.append("keywords MATCH ?")
        params.append(" AND ".join(f'"{t}"' for t in dict.fromkeys(tokens)))
    if number and kind == "clause":
        filters.append("lower(e.title)=?")
        params.append(number)
    if edition:
        pattern = re.compile(re.escape(edition) + r"(?!\d)")
        matching = [s["path"] for s in sources.values()
                    if pattern.match(knowledge.normalized(s["edition"]["label"] or ""))]
        if not matching:
            return []
        require(len(matching) == 1, "ambiguous_reference")
        filters.append("e.source=?")
        params.append(matching[0])
    filters.append("(e.kind!='clause' OR json_extract(e.meta,'$.clause_status')='transcribed')")
    sql = ("SELECT e.*, bm25(keywords,3,1,6) AS relevance FROM keywords "
           "JOIN entries e ON e.rowid=keywords.rowid WHERE " + " AND ".join(filters))
    ranked = []
    for row in db.execute(sql, params):
        meta = decode(row["meta"])
        if number and kind == "room" and number not in {knowledge.normalized(x) for x in meta["identifiers"]}:
            continue
        if number and kind == "table" and not re.search(r"表" + re.escape(number) + r"(?![\da-z.])",
                                                         knowledge.normalized(row["title"])):
            continue
        body = knowledge.normalized(row["title"] + " " + row["text"])
        doc = knowledge.normalized(Path(row["source"]).stem)
        if any(word not in body and word not in doc for word in words):
            continue
        group = 0 if row["kind"] == "clause" else 1 if meta["scope"] == "body" else 2
        rank = (group, sum(word not in body for word in words), row["relevance"], row["id"])
        ranked.append((rank, row))
    require(not number or len(ranked) <= 1, "ambiguous_reference")
    return [row for rank, row in sorted(ranked)]


def _related(db, sources, parsed):
    """Only split short Chinese topic queries. Never drop a source or identifier."""
    kind, words, edition, number = parsed
    words = list(dict.fromkeys(words))
    labels = {knowledge.normalized(Path(s["path"]).stem) for s in sources.values()}
    if (edition or number or kind not in (None, "clause") or not 2 <= len(words) <= 6
            or any(w in labels or not re.fullmatch(r"[一-鿿]{2,12}", w) for w in words)):
        return []
    candidates, best = {}, {}
    counts = Counter()
    for word in words:
        matches = _ranked(db, sources, "clause", [word], "", "")
        for rank, row in enumerate(matches[:32]):
            key = row["id"]
            candidates[key] = row
            counts[key] += 1
            best[key] = min(best.get(key, rank), rank)
    # Prefer overlap, then a strong match for a single term, independent of term order.
    return [candidates[key] for key in sorted(counts, key=lambda k: (-counts[k], best[k], k))]


def search(query: str, *, kind: str | None = None, limit=4, root=ROOT, for_agent=False) -> list[dict]:
    """Default to exact lookup. Agent suggestions are explicitly marked and never replace hits."""
    require(type(query) is str and 0 < len(query.strip()) <= 120 and (kind is None or kind in KINDS)
            and type(limit) is int and 1 <= limit <= 10, "invalid_query")
    parsed = _query(query, kind)
    with _library(root) as (db, generation, reports, sources):
        rows = _ranked(db, sources, *parsed) if parsed else []
        verified = set()
        related = for_agent and not rows and parsed is not None
        if related:
            rows = _related(db, sources, parsed)
        records = []
        for row in rows[:32 if for_agent else limit]:
            if len(records) >= limit and row["kind"] != "clause":
                break
            item = _local_record(db, generation, reports, sources, row, Path(root).absolute(), verified)
            if related:
                item["partial_match"] = True
            records.append(item)
        if not for_agent:
            return records
        # Only the closed projection can promote an item, never a keyword alone.
        reviewed, other = [], []
        for item in records:
            if knowledge_facts.interpret(item)["kind"] == "clause":
                reviewed.append(item)
            elif not related:
                other.append(item)
        return (reviewed + other)[:limit]
