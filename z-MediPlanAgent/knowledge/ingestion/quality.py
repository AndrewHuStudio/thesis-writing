"""Deterministic checks for coverage, provenance, and pilot segmentation."""

from collections import Counter
from pathlib import Path


BLOCKING_REASONS = {
    "parse_failed", "parser_reported_page_error", "render_failed", "block_evidence_failed",
    "unassigned_room_page", "room_sequence_gap", "ambiguous_room_heading",
    "reviewed_clause_evidence_missing",
}


def assess(source, pages, units, issues, profile, processed: Path):
    blocking = [item for item in issues if item["reason"] in BLOCKING_REASONS]
    uncovered = [page["page"] for page in pages if not page["parsed"]]
    if uncovered:
        blocking.append({"reason": "missing_pages", "pages": uncovered})
    expected = Counter(
        block["evidence"]["id"] for page in pages for block in page["blocks"]
    )
    delivered = Counter(block["evidence"]["id"] for unit in units for block in unit["blocks"])
    if expected != delivered:
        blocking.append({"reason": "block_assignment_mismatch"})
    for unit in units:
        if any(item["source_sha256"] != source.sha256 for item in unit["page_evidence"]):
            blocking.append({"reason": "mixed_source_versions", "pages": unit["pages"]})
        if unit["kind"] == "clause" and unit["scope"] != "body":
            blocking.append({"reason": "non_body_clause", "pages": unit["pages"]})
    room_units = [unit for unit in units if unit["kind"] == "room"]
    if profile.get("room_count"):
        room_numbers = [unit["room_number"] for unit in room_units]
        if room_numbers != list(range(1, profile["room_count"] + 1)):
            blocking.append({"reason": "room_catalog_numbering", "found": room_numbers})
        lower, upper = profile["room_pages"]
        assigned = [page for unit in room_units for page in unit["pages"]]
        if assigned != list(range(lower, upper + 1)):
            blocking.append({"reason": "room_catalog_page_coverage", "found": assigned})
        paired = {unit["room_number"]: unit for unit in room_units}
        for number, expected_code, expected_pages in ((1, "R1010104", [23, 24]), (2, "R1010125", [25, 26])):
            unit = paired.get(number, {})
            if unit.get("pages") != expected_pages or (unit.get("room_code") or {}).get("value") != expected_code:
                blocking.append({"reason": "pilot_room_evidence_mismatch", "room_number": number})
            if not any(
                block["kind"] == "image" and block["evidence"].get("crop", {}).get("dpi") == 216
                for block in unit.get("blocks", [])
            ):
                blocking.append({"reason": "pilot_room_diagram_missing", "room_number": number})
    body = {unit["clause_id"]: unit for unit in units if unit["kind"] == "clause"}
    for page in pages:
        for number in sorted(set(page.get("native_clause_numbers", [])) - body.keys()):
            issues.append({"page": page["page"], "clause_id": number, "reason": "native_clause_not_mapped"})
    if source.profile == "clause" and not body:
        blocking.append({"reason": "no_numbered_clauses"})
    if profile.get("body_pages"):
        checks = {
            "1.0.1": ["综合医院"],
            "3.1.6": ["房间内流程"],
            "3.2.2": ["本条删除"],
            "3.2.3": ["本条删除"],
            "5.2.2A": ["预检分诊", "交通区域"],
            "5.2.3": ["2.40", "3.00"],
            "8.1.3": ["严禁采用TN-C接地系统"],
        }
        for identifier, needles in checks.items():
            raw = " ".join(block["text"] for block in body.get(identifier, {}).get("blocks", []))
            if any(needle not in raw for needle in needles):
                blocking.append({"reason": "pilot_clause_text_mismatch", "clause_id": identifier, "expected": needles})
        if body.get("3.1.6", {}).get("pages") != [17, 18]:
            blocking.append({"reason": "pilot_cross_page_clause_mismatch", "clause_id": "3.1.6"})
        tables = [
            block for block in body.get("5.1.3", {}).get("blocks", [])
            if block["kind"] == "table" and block["evidence"].get("crop")
        ]
        if not any("四级导向" in block["text"] for block in tables):
            blocking.append({"reason": "pilot_table_evidence_mismatch", "clause_id": "5.1.3"})
    for page in pages:
        raster = page["evidence"]["page_image"]
        if raster and not (processed / raster["path"]).is_file():
            blocking.append({"page": page["page"], "reason": "missing_evidence_file"})
        for block in page["blocks"]:
            clip = block["evidence"].get("crop")
            if clip and not (processed / clip["path"]).is_file():
                blocking.append({"page": page["page"], "reason": "missing_region_file"})
    return {
        "passed": not blocking,
        "pages_expected": source.pages,
        "pages_parsed": source.pages - len(uncovered),
        "pages_with_evidence": sum(bool(page["evidence"]["page_image"]) for page in pages),
        "pages_with_blocks": sum(bool(page["blocks"]) for page in pages),
        "blocks": sum(expected.values()),
        "units_by_kind": dict(Counter(unit["kind"] for unit in units)),
        "visual_blocks": dict(Counter(
            block["kind"] for page in pages for block in page["blocks"]
            if block["kind"] in {"image", "table", "equation", "chart", "figure"}
        )),
        "room_codes_from_index": sum(unit["appendix_room_code"] is not None for unit in room_units),
        "room_code_status_counts": dict(Counter(unit["room_code_status"] for unit in room_units)),
        "visually_reviewed_recoveries": [
            {"page": page["page"], "text": block["text"], "crop": block["evidence"].get("crop")}
            for page in pages for block in page["blocks"] if block.get("reviewed_against_page")
        ],
        "review_counts": dict(Counter(item["reason"] for item in issues)),
        "blocking": blocking,
        "review_items": issues,
    }
