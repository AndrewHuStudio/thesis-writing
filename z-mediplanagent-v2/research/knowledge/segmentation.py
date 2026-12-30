"""Group source blocks by numbered clause, room, or document section."""

import re
import unicodedata

import pymupdf

from .evidence import ROOM_TITLE
from .source import CLAUSE_ID, Source


TWO_LEVEL = re.compile(r"^\s*(\d{1,2}\s*\.\s*\d{1,3}[A-Z]?)(?=\s|[\u3400-\u9fff(]|$)")
ROOM_CODE = re.compile(r"^R\d{7}$", re.IGNORECASE)
DECORATION = {"header", "footer", "page_number", "index"}
CONTEXT_HEADINGS = re.compile(r"^(本标准用词说明|引用标准名录|参考文献|附[:：]?条文说明|条文说明|制订说明|制定说明)$")


def _normal(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _words(text: str) -> str:
    return re.sub(r"\s+", "", _normal(text))


def _unit(kind, scope, title, pages, blocks, **metadata):
    page_evidence = [page["evidence"] for page in pages]
    return {
        "kind": kind, "scope": scope, "title": title,
        "pages": [page["page"] for page in pages], "page_evidence": page_evidence,
        "blocks": blocks, **metadata,
    }


def _context(page, scope, blocks=None):
    return _unit("page_context", scope, "", [page], page["blocks"] if blocks is None else blocks)


def _contains(bounds, page):
    return bounds and bounds[0] <= page <= bounds[1]


def _clause_scope(page, profile, previous):
    number = page["page"]
    if "body_pages" in profile:
        if _contains(profile["body_pages"], number):
            return "body"
        if _contains(profile.get("commentary_pages"), number):
            return "commentary"
        return "context"
    titles = [
        _words(block["text"]) for block in page["blocks"]
        if block["kind"] in {"paragraph_title", "text"} and len(block["text"]) < 65
    ]
    native = [_words(line) for line in page["native_heading_lines"]]
    if any(CONTEXT_HEADINGS.match(title) for title in titles + native):
        return "commentary" if any("条文说明" in title for title in titles + native) else "context"
    if any(re.match(r"^附录[A-Z]", title) for title in titles + native):
        return "appendix"
    return previous


def _clause_id(block, known_edition):
    if block["kind"] not in {"text", "paragraph_title"}:
        return None
    text = _normal(block["text"])
    match = CLAUSE_ID.match(text)
    if match is None and not known_edition and block["kind"] == "text":
        match = TWO_LEVEL.match(text)
    return _words(match[1]).replace("·", ".") if match else None


def _segment_clauses(pages, profile, issues):
    units = []
    active = None
    scope = "body"
    ordinals = set()
    for page in pages:
        current_scope = _clause_scope(page, profile, scope)
        if current_scope != scope or not page["parsed"]:
            active = None
        scope = current_scope
        context = []
        for block in page["blocks"]:
            number = _clause_id(block, bool(profile.get("body_pages"))) if scope == "body" else None
            if number:
                if number in ordinals:
                    issues.append({"page": page["page"], "clause_id": number, "reason": "duplicate_clause_number"})
                ordinals.add(number)
                clause_status = "deleted" if "本条删除" in _words(block["text"]) else "transcribed"
                active = _unit("clause", scope, number, [page], [block],
                               clause_id=number, clause_status=clause_status)
                units.append(active)
                later = [line for line in block["text"].splitlines()[1:] if CLAUSE_ID.match(_normal(line))]
                if later:
                    issues.append({"page": page["page"], "clause_id": number, "reason": "multiple_clause_starts_in_block"})
                continue
            if block["kind"] in DECORATION:
                context.append(block)
                continue
            if block["kind"] == "paragraph_title" and not (
                active and block["text"].lstrip().startswith(("表", "图", "续表"))
            ):
                active = None
            if active is None:
                context.append(block)
                continue
            if active["pages"][-1] != page["page"]:
                active["pages"].append(page["page"])
                active["page_evidence"].append(page["evidence"])
            active["blocks"].append(block)
        if context or not page["blocks"]:
            units.append(_context(page, scope, context))
        if not page["blocks"]:
            active = None
    return units


def _room_index(frozen, bounds, issues):
    if not bounds:
        return {}
    result = {}
    with pymupdf.open(frozen) as pdf:
        for page_number in range(bounds[0], bounds[1] + 1):
            p = pdf[page_number - 1]
            words = p.get_text("words")
            for x0, y0, x1, y1, token, *_ in words:
                if not ROOM_CODE.fullmatch(token):
                    continue
                center = (y0 + y1) / 2
                matches = [
                    int(item[4]) for item in words
                    if item[0] < p.rect.width * 0.20 and item[4].isascii() and item[4].isdigit()
                    and abs((item[1] + item[3]) / 2 - center) <= max(2, (y1 - y0) / 3)
                ]
                if len(matches) != 1 or matches[0] in result:
                    issues.append({"page": page_number, "reason": "ambiguous_room_index_row", "value": token})
                    continue
                result[matches[0]] = {
                    "value": token.upper(), "page": page_number,
                    "bbox": [x0 / p.rect.width, y0 / p.rect.height, x1 / p.rect.width, y1 / p.rect.height],
                    "origin": "source_native_text",
                }
    return result


def _room_identity(appendix_code, blocks):
    candidates = {}
    for block in blocks:
        if block["kind"] != "table":
            continue
        for token in set(re.findall(r"\bR\d{7}\b", block["text"], flags=re.IGNORECASE)):
            candidates.setdefault(token.upper(), []).append(block["evidence"])
    values = sorted(candidates)
    if appendix_code is None:
        status = "unverified"
    elif not values:
        status = "appendix_only"
    elif values == [appendix_code["value"]]:
        status = "corroborated"
    else:
        status = "conflict"
    return {
        "room_code": appendix_code if status in {"appendix_only", "corroborated"} else None,
        "room_code_status": status,
        "appendix_room_code": appendix_code,
        "ocr_room_code_candidates": [
            {"value": value, "origin": "source_transcription", "evidence": candidates[value]} for value in values
        ],
    }


def _segment_rooms(pages, profile, frozen, issues):
    bounds = profile.get("room_pages")
    if not bounds:
        issues.append({"reason": "room_catalog_bounds_unverified"})
        return _segment_sections(pages)
    room_index = _room_index(frozen, profile.get("room_index_pages"), issues)
    units, group = [], []
    ordinal = 0
    title = ""
    by_number = {page["page"]: page for page in pages}

    def save_room():
        if not group:
            return
        blocks = [block for page in group for block in page["blocks"]]
        known = room_index.get(ordinal)
        if known:
            known = {**known, "evidence": by_number[known["page"]]["evidence"]}
        identity = _room_identity(known, blocks)
        if identity["room_code_status"] in {"conflict", "unverified"}:
            issues.append({
                "page": group[0]["page"], "room_number": ordinal,
                "reason": "room_code_unverified_or_conflicting",
                "appendix_code": known["value"] if known else None,
                "ocr_candidates": [item["value"] for item in identity["ocr_room_code_candidates"]],
            })
        for required, reason in (("image", "room_diagram_not_separated"), ("table", "room_table_not_separated")):
            if not any(block["kind"] == required for block in blocks):
                issues.append({"page": group[0]["page"], "room_number": ordinal, "reason": reason})
        units.append(_unit(
            "room", "catalog", title, group, blocks,
            room_number=ordinal, numeric_values_verified=False, **identity,
        ))

    for page in pages:
        if not _contains(bounds, page["page"]):
            save_room()
            group = []
            units.append(_context(page, "room_index" if _contains(profile.get("room_index_pages"), page["page"])
                                  else "context"))
            continue
        candidates = [match for line in page["native_heading_lines"] if (match := ROOM_TITLE.match(line))]
        if len(candidates) == 1:
            match = candidates[0]
            next_ordinal = int(match[1])
            if next_ordinal != ordinal + 1:
                issues.append({"page": page["page"], "reason": "room_sequence_gap", "room_number": next_ordinal})
            save_room()
            ordinal, title = next_ordinal, match[2].strip()
            group = [page]
        elif group:
            group.append(page)
            if candidates:
                issues.append({"page": page["page"], "reason": "ambiguous_room_heading"})
        else:
            units.append(_context(page, "catalog"))
            issues.append({"page": page["page"], "reason": "unassigned_room_page"})
    save_room()
    return units


def _segment_sections(pages):
    result, active = [], None
    for page in pages:
        if not page["blocks"]:
            result.append(_context(page, "context"))
            active = None
        for block in page["blocks"]:
            if active is None or block["kind"] == "paragraph_title":
                active = _unit("section", "reference", block["text"] if block["kind"] == "paragraph_title" else "",
                               [], [])
                result.append(active)
            if not active["pages"] or active["pages"][-1] != page["page"]:
                active["pages"].append(page["page"])
                active["page_evidence"].append(page["evidence"])
            active["blocks"].append(block)
    return result


def segment(source: Source, pages, profile, frozen, issues):
    if source.profile == "clause":
        return _segment_clauses(pages, profile, issues)
    if source.profile == "room":
        return _segment_rooms(pages, profile, frozen, issues)
    return _segment_sections(pages)
