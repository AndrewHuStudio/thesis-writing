"""Project the active ingestion products into searchable records with evidence."""

import hashlib
import html
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ..ingestion.vision.catalog import VISUAL, confined, group_tables, rows

TEXT_BLOCKS = {"text", "paragraph_title", "doc_title", "list", "page_footnote", "footnote", "index", "equation"}
VISION_FIELDS = {
    "drawing_type": "图纸类型", "spatial_functions": "空间功能", "equipment_and_furniture": "家具设备",
    "visible_text": "图面标注", "image_facts": "图面事实记录", "text_facts": "正文事实记录",
    "table_purpose": "表格内容", "applicability": "表格适用范围", "headers": "表头", "rows": "表格行",
    "units": "单位", "footnotes": "表注",
}
SCOPE_NAME = {"commentary": "条文说明", "appendix": "附录", "room_index": "房间索引"}
MAX_PART_BYTES = 7400


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def clean(value):
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def text_lines(values):
    return "\n".join(dict.fromkeys(line for value in values if (line := clean(value))))


def annotations(block, key):
    return [a["text"] for a in block.get(key, []) if a.get("text")]


def table_lines(text):
    text = re.sub(r"</tr\s*>", "\n", text or "", flags=re.I)
    text = re.sub(r"</t[dh]\s*>", " | ", text, flags=re.I)
    text = re.sub(r"</?[A-Za-z][^>]*>", "", text)
    return [line for line in html.unescape(text).splitlines() if not re.fullmatch(r"[| :\-]+", line)]


def fact_text(value):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, list):
        return "；".join(filter(None, map(fact_text, value)))
    if isinstance(value, dict):
        return "；".join(
            f"{key} {text}" for key, item in value.items()
            if key not in {"evidence_ids", "region", "basis", "confidence"}
            and (text := fact_text(item))
        )
    return ""


def visual_lines(knowledge):
    for key, label in VISION_FIELDS.items():
        raw = knowledge.get(key)
        for value in raw if isinstance(raw, list) else [raw]:
            if isinstance(value, dict) and "statement" in value:
                value = value["statement"]
            if text := fact_text(value):
                yield f"{label} {text}"


def evidence_set(items):
    evidence = {}
    for item in items:
        key = (item["page"], item.get("id") or "")
        evidence.setdefault(key, {}).update(item)
    return [item for _, item in sorted(evidence.items())]


def room_codes(unit):
    return [
        item for item in [unit.get("room_code"), unit.get("appendix_room_code"),
                          *unit.get("ocr_room_code_candidates", [])]
        if isinstance(item, dict) and item.get("value")
    ]


def code_evidence(codes):
    for code in codes:
        evidence = code.get("evidence")
        if isinstance(evidence, list):
            yield from evidence
        elif evidence:
            yield evidence


@dataclass(frozen=True)
class Record:
    id: str
    kind: str
    title: str
    text: str
    meta: dict

    def parts(self):
        source = Path(self.meta["source"]["path"]).stem
        edition = self.meta["source"]["edition"].get("label")
        header = "｜".join(dict.fromkeys(filter(None, (source, edition, self.title))))
        prefix = header + "\n"
        budget = MAX_PART_BYTES - len(prefix.encode("utf-8"))
        if budget <= 0:
            raise ValueError(f"Search header exceeds the embedding budget: {self.id}")
        part = ""
        for line in self.text.splitlines():
            while len(line.encode("utf-8")) > budget:
                raw = line.encode("utf-8")
                head = raw[:budget].decode("utf-8", errors="ignore")
                if part:
                    yield prefix + part
                    part = ""
                yield prefix + head
                line = line[len(head):]
            combined = part + "\n" + line if part else line
            if len(combined.encode("utf-8")) > budget:
                yield prefix + part
                combined = line
            part = combined
        if part:
            yield prefix + part


def unit_record(unit, source, clause_evidence):
    kind = unit["kind"]
    scope = unit["scope"]
    blocks = unit["blocks"]
    codes = room_codes(unit)
    identifiers = [unit.get("clause_id"), *(code["value"] for code in codes)]
    identifiers = list(dict.fromkeys(filter(None, identifiers)))
    title = unit.get("title") or f"{SCOPE_NAME.get(scope, '资料正文')} PDF 第 {unit['pages'][0]} 页"
    all_evidence = [*unit["page_evidence"], *(b["evidence"] for b in blocks),
                    *code_evidence(codes)]
    content = text_lines([
        *identifiers,
        *(block.get("text") for block in blocks
          if block["kind"] in TEXT_BLOCKS
          and (kind != "page_context" or block["evidence"].get("id") not in clause_evidence)),
    ])
    if not content:
        return None
    clause_status = unit.get("clause_status")
    return Record(
        f"{source['document_id']}:{source['version']}:unit:{unit['unit_id']}", kind, title, content,
        {
            "source": source, "unit_ids": [unit["unit_id"]], "scope": scope,
            "identifiers": identifiers, "clause_status": clause_status,
            "normative": kind == "clause" and scope == "body" and clause_status == "transcribed"
            and source["edition"].get("status") == "pinned_local_edition",
            "room_code_status": unit.get("room_code_status"), "room_codes": codes,
            "numeric_values_verified": unit.get("numeric_values_verified"),
            "evidence": evidence_set(all_evidence),
        },
    )


def asset_record(kind, blocks, source, units, approved):
    anchor = blocks[0]["evidence"]["id"]
    captions = [caption for block in blocks for caption in annotations(block, "captions")]
    owners = [units[unit_id] for unit_id in dict.fromkeys(block["unit_id"] for block in blocks)]
    vision, path = approved if approved else ({}, None)
    knowledge = vision.get("knowledge", {})
    title = next(iter(filter(None, [
        *captions, fact_text(knowledge.get("table_title" if kind == "table" else "title")),
        *(owner.get("title") for owner in owners),
    ])), f"{'表格' if kind == 'table' else '图纸'} PDF 第 {blocks[0]['evidence']['page']} 页")
    lines = [*captions]
    if kind == "table":
        for block in blocks:
            lines.extend(table_lines(block.get("text")))
            lines.extend(annotations(block, "footnotes"))
    else:
        lines.extend(f"图内识别候选 {text}" for block in blocks
                     if block.get("origin") == "machine_ocr_candidate" and (text := clean(block.get("text"))))
    if approved:
        lines.extend(visual_lines(knowledge))
    content = text_lines(lines)
    if not content and not approved:
        return None
    content = text_lines([*(owner.get("title") for owner in owners), *content.splitlines()])
    evidence = evidence_set([*(b["evidence"] for b in blocks), *vision.get("evidence", []),
                             *(b for b in vision.get("context", []) if b.get("id"))])
    identifiers = [owner.get("clause_id") for owner in owners]
    identifiers.extend(code["value"] for owner in owners for code in room_codes(owner))
    if knowledge.get("table_number"):
        identifiers.append("表 " + fact_text(knowledge["table_number"]))
    return Record(
        f"{source['document_id']}:{source['version']}:{kind}:{anchor}", kind, title, content or title,
        {
            "source": source, "unit_ids": [owner["unit_id"] for owner in owners],
            "scope": owners[0]["scope"], "identifiers": list(dict.fromkeys(filter(None, identifiers))),
            "normative": False, "target_evidence_ids": [b["evidence"]["id"] for b in blocks],
            "source_origins": sorted({b["origin"] for b in blocks}), "evidence": evidence,
            "vision": ({
                "id": vision["id"], "path": path, "signature": vision["signature"],
                "model": vision["model"], "verification": vision.get("verification"),
            } if approved else None),
        },
    )


def load_approved(processed, summary_path, active):
    raw = summary_path.read_bytes()
    summary = json.loads(raw)
    items = summary["items"]
    statuses = Counter(item["status"] for item in items)
    if statuses != summary["corpus_statuses"] or len({item["id"] for item in items}) != len(items):
        raise ValueError("Visual acceptance manifest has inconsistent statuses or duplicate IDs")
    approved = {}
    stale = 0
    for item in items:
        if item["status"] != "enhanced":
            continue
        if item["document"] not in active:
            stale += 1
            continue
        relative = "vision/" + item["enhancement"]
        vision = json.loads(confined(processed, relative).read_bytes())
        current = active[item["document"]]
        origin = vision["source"]
        if (origin["sha256"], origin["build_signature"], origin["foundation_build"]) != (
            current["version"], current["build_signature"], current["foundation_build"],
        ):
            stale += 1
            continue
        targets = tuple(sorted(item["evidence_ids"]))
        key = (item["document"], item["kind"], targets)
        if (vision["status"] != "enhanced" or vision["id"] != item["id"] or vision["kind"] != item["kind"]
            or origin["path"] != item["document"] or origin["document_id"] != current["document_id"]
            or tuple(sorted(e["id"] for e in vision["evidence"])) != targets or key in approved):
            raise ValueError(f"Visual acceptance record conflicts with its evidence: {item['id']}")
        approved[key] = vision, relative
    return approved, {"vision_manifest_sha256": hashlib.sha256(raw).hexdigest(),
                      "vision_statuses": dict(statuses), "vision_stale": stale}


def load_corpus(processed, vision_summary):
    processed = processed.resolve()
    raw = (processed / "metadata" / "inventory.json").read_bytes()
    inventory = json.loads(raw)["documents"]
    active = {}
    for name, entry in sorted(inventory.items()):
        if entry["status"] != "processed" or not entry["quality"]["passed"]:
            continue
        source = entry["source"]
        if source["relative_path"] != name:
            raise ValueError(f"Inventory source does not match its key: {name}")
        snapshot = entry["source_snapshot"]
        if not confined(processed, snapshot).is_file():
            raise FileNotFoundError(f"Frozen original is missing for {name}")
        active[name] = {
            "path": name, "document_id": source["document_id"], "version": source["sha256"],
            "build_signature": entry["build_signature"],
            "foundation_build": Path(entry["products"]["chunks"]).parent.name,
            "edition": {key: entry["edition"].get(key) for key in ("label", "status", "effective_from", "primary_source")},
            "snapshot": snapshot,
        }
    if not active:
        raise ValueError("The inventory has no quality-passed document versions")
    approved, manifest = load_approved(processed, vision_summary, active)
    records = {}
    for name, source in active.items():
        products = inventory[name]["products"]
        items = rows(confined(processed, products["chunks"]))
        units = {unit["unit_id"]: unit for unit in items}
        if len(units) != len(items) or any(
            (unit["source_sha256"], unit["document_id"], unit["source_path"])
            != (source["version"], source["document_id"], name) for unit in items
        ):
            raise ValueError(f"Knowledge units conflict with the active document: {name}")
        clause_evidence = {
            b["evidence"].get("id") for u in items if u["kind"] == "clause" for b in u["blocks"]
            if b["evidence"].get("id")
        }
        for unit in items:
            if record := unit_record(unit, source, clause_evidence):
                records[record.id] = record

        tables = group_tables(rows(confined(processed, products["tables"])))
        drawings = {b["evidence"]["id"]: [dict(b, unit_id=unit["unit_id"])]
                    for unit in items for b in unit["blocks"] if b["kind"] in VISUAL and b["evidence"].get("id")}
        for kind, groups in (("table", tables), ("drawing", drawings.values())):
            for blocks in groups:
                targets = tuple(sorted(b["evidence"]["id"] for b in blocks))
                vision = approved.pop((name, kind, targets), None)
                if vision and not {u["unit_id"] for u in vision[0]["units"]}.issubset(units):
                    raise ValueError(f"Visual item has a missing parent: {vision[0]['id']}")
                if record := asset_record(kind, blocks, source, units, vision):
                    if record.id in records:
                        raise ValueError(f"Duplicate asset anchor: {record.id}")
                    records[record.id] = record

    if approved:
        _, entry = next(iter(approved.items()))
        raise ValueError(f"{len(approved)} approved visual records have no source asset: {entry}")
    manifest.update({"inventory_sha256": hashlib.sha256(raw).hexdigest(), "sources": list(active.values())})
    return records, manifest
