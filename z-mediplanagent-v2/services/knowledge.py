"""Local, version-bound professional evidence. CLI reads are never model calls."""
import argparse
from hashlib import file_digest
from pathlib import Path
import re
import sys
from unicodedata import normalize

from infrastructure.data import Denied, decode, encode, fingerprint, require

ROOT = Path(__file__).resolve().parents[1] / "knowledge" / "runtime"
# An opaque alphabetic reference, not a file name or a guessable page number.
REFERENCE = "[a-p]{64}"


def evidence_id(info, segment):
    return fingerprint([info, segment]).translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))


def normalized(text):
    return "".join(normalize("NFKC", text).casefold().split())


def excerpt(row):
    """Render only the OCR square-metre notation. The local transcription stays intact."""
    result = {k: row[k] for k in ("id", "document", "page", "scope", "title", "kind", "offset")}
    result["text"] = re.sub(r"\$(\d+(?:\.\d+)?)m\^\{2\}\$", r"\1m²", row["text"])
    return result


def locator(row):
    return {k: row[k] for k in ("id", "document", "page", "title", "scope", "kind")}


def validate_segment(info, row, key):
    """Verify the original version and the complete slice before projecting any field."""
    require(type(row) is dict and set(row) == {"title", "kind", "scope", "page", "offset", "text"}
            and type(info["version"]) is str and re.fullmatch("[0-9a-f]{64}", info["version"])
            and type(info["pages"]) is int and type(row["page"]) is int
            and 1 <= row["page"] <= info["pages"] and type(row["offset"]) is int and row["offset"] >= 0
            and type(row["title"]) is str and (row["title"] == "" or row["title"].strip())
            and type(row["text"]) is str and row["text"].strip() and len(row["text"]) <= 480
            and evidence_id(info, row) == key, "invalid_evidence")


def asset(root, name):
    path = root / name
    require(path.parent == root and path.resolve() == path and path.is_file()
            and path.stat().st_nlink == 1, "knowledge_unavailable")
    return path


def catalog(root=ROOT):
    reports = decode(asset(root, "active.json").read_bytes())
    require(type(reports) is list and 0 < len(reports) <= 500, "invalid_catalog")
    for item in reports:
        for key in ("index", "version"):
            require(re.fullmatch("[a-f0-9]{64}", item[key]), "invalid_catalog")
    return reports


def records(report, root):
    key = report["index"]
    content = decode(asset(root, key + ".json").read_bytes())
    require(fingerprint(content) == key and all(report[k] == v for k, v in content["info"].items()),
            "index_changed")
    return content


def verify_pdf(info, root):
    with asset(root, info["version"] + ".pdf").open("rb") as pdf:
        require(file_digest(pdf, "sha256").hexdigest() == info["version"], "source_changed")


def read_many(keys, root=ROOT):
    wanted = set(keys)
    if not wanted:
        return {}
    require(all(re.fullmatch(REFERENCE, key) for key in wanted), "invalid_reference")
    found = {}
    for report in catalog(root):
        content = records(report, root)
        matching = wanted.intersection(content["records"])
        if not matching:
            continue
        info = content["info"]
        verify_pdf(info, root)
        for key in matching:
            row = content["records"][key]
            validate_segment(info, row, key)
            found[key] = dict(id=key, **info, **row)
        if wanted == found.keys():
            return found
    raise Denied("evidence_withdrawn")


def search(query, *, permitted=None, root=ROOT, limit=5):
    terms = [normalized(x) for x in query.split()]
    require(terms and len(query) <= 120 and 1 <= limit <= 10, "invalid_query")
    hits = []
    for report in catalog(root):
        content = records(report, root)
        info = content["info"]
        for key, row in content["records"].items():
            if permitted is not None and key not in permitted:
                continue
            title = normalized(row["title"])
            full = normalized(info["document"] + " " + row["title"] + " " + row["text"])
            if all(word in full for word in terms):
                score = sum((word == title) * 5 + (word in title) * 2 for word in terms)
                hits.append((-score, row["page"], key, info, row))
    results = []
    verified = set()
    for _, _, key, info, row in sorted(hits, key=lambda hit: hit[:3])[:limit]:
        if info["version"] not in verified:
            verify_pdf(info, root)
            verified.add(info["version"])
        validate_segment(info, row, key)
        results.append(locator(dict(id=key, **info, **row)))
    return results


def main(argv):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", choices=("import", "status", "search", "read", "find", "inspect"))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args(argv)
    if bool(args.value) == (args.action == "status"):
        parser.error("knowledge import DIRECTORY | status | search QUERY | read ID | find QUERY | inspect ID")
    try:
        if args.action == "import":
            from .knowledge_import import build
            result = build(args.value)
        elif args.action == "status":
            reports = catalog()
            for row in reports:
                records(row, ROOT)
                verify_pdf(row, ROOT)
            result = dict(documents=reports)
        elif args.action in ("find", "inspect"):
            from . import knowledge_facts, knowledge_index
            if args.action == "find":
                hits = [{k: v for k, v in row.items() if k in ("id", "document", "title", "kind", "pages", "edition")}
                        for row in knowledge_index.search(args.value)]
                result = dict(status="found" if hits else "no_match", hits=hits)
            else:
                item = knowledge_index.read(args.value)
                result = dict(evidence=item, assessment=knowledge_facts.interpret(item),
                              original="knowledge/runtime/" + item["version"] + ".pdf")
        elif args.action == "search":
            hits = search(args.value)
            result = dict(status="found" if hits else "no_match", hits=hits)
        else:
            item = read_many([args.value])[args.value]
            result = dict(evidence=item, excerpt=excerpt(item),
                          original="knowledge/runtime/" + item["version"] + ".pdf")
        sys.stdout.buffer.write(encode(dict(attempts=0) | result) + b"\n")
        return 2 if result.get("failed") else 0
    except (Denied, OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        code = str(exc) if isinstance(exc, Denied) else "knowledge_unavailable"
        sys.stderr.buffer.write(encode(dict(status="refused", reason=code)) + b"\n")
        return 2
