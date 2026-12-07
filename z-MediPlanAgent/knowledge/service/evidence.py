"""Read selected excerpts and image locators from the frozen processing outputs."""

import json
from pathlib import Path

from ..ingestion.vision.catalog import confined, rows


def file_reference(root, asset_path):
    path = confined(root, asset_path)
    return {"path": asset_path, "uri": path.as_uri(), "available": path.is_file()}


def source_reference(root, source):
    return {
        "title": Path(source["path"]).stem,
        "path": source["path"],
        "type": source["path"].split("/", 1)[0],
        "version_sha256": source["version"],
        "edition": source["edition"],
        "original_pdf": file_reference(root, source["snapshot"]),
    }


def locators(meta, *, page=None, evidence_id=None):
    items = meta["evidence"]
    targets = set(meta.get("target_evidence_ids", ()))
    if evidence_id:
        return [item for item in items if item.get("id") == evidence_id and (page is None or item["page"] == page)]
    if page is not None:
        items = [item for item in items if item["page"] == page]
    matching = [item for item in items if item.get("id") in targets] if targets else []
    return matching or items


def locator_reference(root, locator):
    result = {"page": locator["page"], "evidence_id": locator.get("id"), "bbox": locator.get("bbox")}
    for kind in ("crop", "page_image"):
        if asset := locator.get(kind):
            result[kind] = file_reference(root, asset["path"])
    if label := locator.get("pdf_page_label"):
        result["page_label"] = label
    return result


def summary_locators(root, meta):
    by_page = {}
    for locator in locators(meta):
        previous = by_page.get(locator["page"])
        if previous is None or (locator.get("crop") and not previous.get("crop")):
            by_page[locator["page"]] = locator
    return [locator_reference(root, locator) for locator in list(by_page.values())[:6]]


def basis(meta):
    result = {
        "normative_clause": meta["normative"],
        "scope": meta["scope"],
        "clause_status": meta.get("clause_status"),
        "room_code_status": meta.get("room_code_status"),
        "numeric_values_verified": meta.get("numeric_values_verified"),
    }
    if vision := meta.get("vision"):
        result["visual_enhancement"] = {
            "verification": vision["verification"], "model": vision["model"],
        }
    return result


def excerpt(value, maximum):
    value = (value or "").strip()
    return value[:maximum] + ("…" if len(value) > maximum else "")


def unit_excerpts(root, meta, selected):
    source = meta["source"]
    build = Path("chunks") / source["document_id"] / source["version"] / source["foundation_build"]
    units_path = confined(root, build / "units.jsonl")
    if not units_path.is_file():
        return [], "processed_units_unavailable"
    ids = {item["id"] for item in selected if item.get("id")}
    pages = {item["page"] for item in selected}
    result = {}
    for unit in rows(units_path):
        if unit["unit_id"] not in meta["unit_ids"]:
            continue
        for block in unit["blocks"]:
            ev = block["evidence"]
            if ev["page"] not in pages or (ids and ev.get("id") not in ids):
                continue
            if block["kind"] in {"page_number", "header", "footer"}:
                continue
            captions = [caption["text"] for caption in block.get("captions", []) if caption.get("text")]
            text = excerpt(block.get("text"), 1250)
            if text or captions:
                result[(ev["page"], ev.get("id"))] = {
                    "page": ev["page"], "evidence_id": ev.get("id"), "kind": block["kind"],
                    "origin": block["origin"], "text": text, "captions": [excerpt(t, 300) for t in captions[:4]],
                }
    return list(result.values())[:6], None


def visual_excerpts(root, meta, selected):
    vision = meta.get("vision")
    if not vision:
        return [], None
    path = confined(root, vision["path"])
    if not path.is_file():
        return [], "visual_record_unavailable"
    record = json.loads(path.read_bytes())
    if record["signature"] != vision["signature"] or record["status"] != "enhanced":
        return [], "visual_record_version_mismatch"
    ids = {item["id"] for item in selected if item.get("id")}
    facts = []
    for kind in ("image_facts", "text_facts"):
        for fact in record["knowledge"].get(kind, []):
            if not isinstance(fact, dict) or not ids.intersection(fact.get("evidence_ids") or []):
                continue
            facts.append({"kind": kind, "statement": excerpt(fact["statement"], 650),
                          "evidence_ids": fact["evidence_ids"], "region": fact.get("region")})
            if len(facts) == 8:
                return facts, None
    return facts, None


def read_record_evidence(root, meta, selected):
    source = source_reference(root, meta["source"])
    regions = [locator_reference(root, item) for item in selected[:8]]
    blocks, missing_units = unit_excerpts(root, meta, selected)
    observations, missing_vision = visual_excerpts(root, meta, selected)
    issues = list(filter(None, (missing_units, missing_vision)))
    if not source["original_pdf"]["available"]:
        issues.append("original_pdf_unavailable")
    if any(not any(region.get(key, {}).get("available") for key in ("crop", "page_image"))
           for region in regions):
        issues.append("some_images_unavailable")
    return {
        "status": "partial" if issues else "ok", "issues": issues, "source": source, "reliability": basis(meta),
        "locations": regions, "source_excerpts": blocks, "visual_observations": observations,
        "has_more_locations": len(selected) > len(regions),
    }
