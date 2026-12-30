"""Read visual candidates from the active inventory and reuse its source evidence."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path


VISUAL = {"image", "figure", "chart", "diagram"}
TABLE_NUMBER = re.compile(r"表\s*([0-9]+(?:\s*[.．]\s*[0-9]+)*[A-Za-z]?)")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def confined(root, relative):
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Evidence escapes processed directory: {relative}")
    return target


def rows(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def annotation(block, key):
    return [item["text"] for item in block.get(key, []) if item.get("text")]


def table_meta(block):
    text = block.get("text") or ""
    spans = bool(re.search(r'(?:rowspan|colspan)\s*=\s*["\']?[2-9]', text, re.I))
    markdown = [line for line in text.splitlines() if line.lstrip().startswith("|")]
    widths = {line.strip().rstrip("|").count("|") for line in markdown}
    rectangular = bool(3 <= len(markdown) <= 7 and len(widths) == 1) or (
        2 <= len(re.findall(r"<tr\b", text, re.I)) <= 6 and not spans
        and len({len(re.findall(r"<t[dh]\b", row, re.I))
                 for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.I | re.S)}) == 1
    )
    return {"merged": spans, "continuation": continuation(block), "simple_grid": rectangular,
            "reviewed_against_page": bool(block.get("reviewed_against_page")), "empty_transcription": not text.strip(),
            "simple_table_transcription": text if rectangular and len(text) <= 1800 else None}


def continuation(block):
    return block.get("continues_previous") or any("续表" in text for text in annotation(block, "captions"))


def table_number(block):
    match = TABLE_NUMBER.search(" ".join(annotation(block, "captions")))
    return re.sub(r"\s+", "", match[1]).replace("．", ".").upper() if match else None


def group_tables(tables):
    groups = []
    for block in sorted(tables, key=lambda item: item["evidence"]["id"]):
        page = block["evidence"]["page"]
        number = table_number(block)
        if continuation(block) and number:
            previous = next((group for group in reversed(groups)
                             if table_number(group[0]) == number
                             and page - group[-1]["evidence"]["page"] == 1), None)
            if previous is not None:
                previous.append(block)
                continue
        # An unnamed continuation remains independently traceable and requires review.
        groups.append([block])
    return groups


def text_index(units):
    pages = defaultdict(dict)
    for unit in units.values():
        for block in unit["blocks"]:
            ev = block["evidence"]
            if (block["kind"] in {"text", "paragraph_title", "page_footnote", "footnote"}
                    and block.get("text") and ev.get("id")):
                pages[ev["page"]][ev["id"]] = (unit["unit_id"], block)
    return pages


def nearby_text(index, unit, evidence):
    page = evidence["page"]
    same_page = list(index[page].values())
    if unit["kind"] in {"clause", "room"}:
        same_page = [(owner, block) for owner, block in same_page if owner == unit["unit_id"]]
        if not same_page:
            same_page = [(owner, block) for adjacent in (page - 1, page + 1)
                         for owner, block in index[adjacent].values() if owner == unit["unit_id"]]
    target = evidence.get("bbox")

    def distance(item):
        block = item[1]
        box = block["evidence"].get("bbox")
        if not target or not box:
            return (1, 0, block["evidence"]["id"])
        dx = max(0, target[0] - box[2], box[0] - target[2])
        dy = max(0, target[1] - box[3], box[1] - target[3])
        return (0, dx + dy, block["evidence"]["id"])

    same_page.sort(key=distance)
    return [{"id": block["evidence"]["id"], "page": block["evidence"]["page"], "unit_id": owner,
             "bbox": block["evidence"].get("bbox"), "origin": block.get("origin"),
             "text": block["text"][:650]} for owner, block in same_page[:4]]


@dataclass(frozen=True)
class Candidate:
    id: str
    source: dict
    kind: str
    policy: str
    units: tuple
    evidence: tuple
    context: tuple
    table: dict | None
    duplicate_of: str | None = None

    def snapshot(self):
        return {**self.__dict__, "units": list(self.units), "evidence": list(self.evidence),
                "context": list(self.context)}

    def metadata(self):
        return {
            "document": self.source["path"], "profile": self.source["profile"], "policy": self.policy,
            "kind": self.kind, "units": [dict(owner, title=owner.get("title") if owner.get("kind")
                                              in {"clause", "room"} else None) for owner in self.units],
            "table_structure": self.table,
            "targets": [{"id": item["id"], "page": item["page"], "captions": item["captions"]}
                        for item in self.evidence],
            "associated_text": self.context,
        }


def candidates(processed, policies, names=()):
    inventory = json.loads((processed / "metadata/inventory.json").read_text("utf-8"))["documents"]
    unknown = set(names) - inventory.keys()
    if unknown:
        raise ValueError(f"Unknown inventory entries: {sorted(unknown)}")
    for name, entry in sorted(inventory.items()):
        if names and name not in names:
            continue
        if entry.get("status") != "processed" or not entry.get("quality", {}).get("passed"):
            if name in names:
                raise ValueError(f"Foundation is not ready: {name}")
            continue
        source = entry["source"]
        products = entry["products"]
        identity = {
            "path": name, "document_id": source["document_id"], "sha256": source["sha256"],
            "foundation_build": Path(products["chunks"]).parent.name,
            "build_signature": entry["build_signature"], "profile": source["profile"],
            "edition": entry["edition"].get("label"),
        }
        units = {unit["unit_id"]: unit for unit in rows(confined(processed, products["chunks"]))}
        local_text = text_index(units)
        figures = [[dict(block, unit_id=unit_id)] for unit_id, unit in units.items()
                   for block in unit["blocks"] if block["kind"] in VISUAL and block["evidence"].get("id")]
        tables = [block for block in rows(confined(processed, products["tables"])) if block["evidence"].get("id")]
        groups = sorted(figures + group_tables(tables), key=lambda group: group[0]["evidence"]["id"])
        seen = {}
        for _, occurrences in groupby(groups, key=lambda group: group[0]["evidence"]["id"]):
            group = next(occurrences)
            targets, associated, owners = [], {}, {}
            for block in group:
                unit = units[block["unit_id"]]
                owners[unit["unit_id"]] = {k: unit[k] for k in ("unit_id", "title", "kind", "scope")}
                ev = block["evidence"]
                targets.append({**{k: ev.get(k) for k in ("id", "page", "bbox", "crop", "page_image")},
                                "captions": annotation(block, "captions"),
                                "footnotes": annotation(block, "footnotes")})
                for text in nearby_text(local_text, unit, ev):
                    associated[text["id"]] = text
            kind = "table" if group[0]["kind"] == "table" else "drawing"
            table = table_meta(group[0]) if kind == "table" else None
            if table is not None and len(group) > 1:
                table.update(continuation=True, linked_pages=len(group))
            policy = policies.get(source["profile"], policies["default"])
            first = targets[0]["id"]
            ID = f"{source['document_id']}-{first}"
            images = [item.get("crop") or item.get("page_image") or {} for item in targets]
            dupe_key = digest([kind, [img.get("sha256") for img in images],
                              [item["captions"] for item in targets],
                              [item["text"] for item in associated.values()],
                              [(owner["title"], owner["scope"]) for owner in owners.values()],
                              [block.get("text") for block in group] if table else None])
            duplicate = seen.get(dupe_key) if all(img.get("sha256") for img in images) else None
            seen.setdefault(dupe_key, ID)
            yield Candidate(ID, identity, kind, policy, tuple(owners.values()), tuple(targets),
                            tuple(associated.values()), table, duplicate)
