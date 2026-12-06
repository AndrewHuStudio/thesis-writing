"""Checkpointed classification and extraction using the benchmark API client."""

import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

from PIL import Image

from ...evaluation.vlm_benchmark.run import APP, PARAMS, digest, image_part, request, write_json
from .catalog import confined

MAIN_MODEL = "qwen4-max"
REVIEW_MODEL = "gemini-4-carbon"
SCHEMA_VERSION = 1
REVIEW_FORMAT_VERSION = 2
RETRYABLE = {None, 408, 429, 500, 502, 503, 504}
FACTS = ("image_facts", "text_facts", "inferences", "uncertain_items")


def read_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text("utf-8"))


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def prompts():
    root = APP / "prompts/knowledge"
    return {kind: (root / f"vlm_{kind}.md").read_text("utf-8")
            for kind in ("value", "drawing", "table", "evidence")}


def parse_object(raw, allow_repair=False):
    try:
        result = json.loads(raw)
        repaired = False
    except (TypeError, ValueError):
        if not allow_repair or not raw or "{" not in raw or "}" not in raw:
            return None, False
        try:
            result = json.loads(raw[raw.index("{"):raw.rindex("}") + 1], strict=False)
            repaired = True
        except ValueError:
            return None, False
    return (result, repaired) if isinstance(result, dict) else (None, False)


def repair_review_keys(data, expected, evidence_ids=()):
    def repair(record, fields):
        result = {}
        for key, value in record.items():
            compact = re.sub(r"\s+", "", key)
            canonical = compact if compact in fields else key
            if canonical in result:
                raise ValueError("Ambiguous response keys")
            result[canonical] = value
        return result

    try:
        result = repair(data, expected | set(FACTS))
        for field in FACTS:
            if isinstance(result.get(field), list):
                repaired = []
                for item in result[field]:
                    if isinstance(item, dict):
                        item = repair(item, {"statement", "evidence_ids", "region"})
                        if isinstance(item.get("evidence_ids"), list):
                            refs = []
                            for ref in item["evidence_ids"]:
                                compact = re.sub(r"\s+", "", ref) if isinstance(ref, str) else None
                                refs.append(compact if compact in evidence_ids else ref)
                            item["evidence_ids"] = refs
                    repaired.append(item)
                result[field] = repaired
        return result
    except ValueError:
        return data


def decisions(data, ids):
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return {}
    result, repeated = {}, set()
    for item in data["items"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] not in ids:
            continue
        ID = item["id"]
        if ID in result:
            repeated.add(ID)
            continue
        grade, action, reason = (item.get(key) for key in ("grade", "action", "reason"))
        if grade not in ("A", "B", "C", None) or action not in ("enhance", "skip", "review"):
            continue
        if not isinstance(reason, str) or not reason.strip():
            continue
        if (grade is None and action != "review") or (grade == "C" and action != "skip"):
            continue
        result[ID] = {"grade": grade, "action": action, "reason": reason.strip()}
    return {ID: item for ID, item in result.items() if ID not in repeated}


def check_extraction(candidate, data, expected):
    if not data or not expected.issubset(data):
        return "missing_output_fields"
    if not isinstance(data.get("semantic_summary"), str) or not data["semantic_summary"].strip():
        return "missing_semantic_summary"
    image_ids = {ev["id"] for ev in candidate.evidence}
    text_ids = {ev["id"] for ev in candidate.context}
    allowed = {"image_facts": image_ids, "text_facts": text_ids,
               "inferences": image_ids | text_ids, "uncertain_items": image_ids | text_ids}
    for key in FACTS:
        if not isinstance(data.get(key), list):
            return f"invalid_{key}"
        for item in data[key]:
            if not isinstance(item, dict) or not isinstance(item.get("statement"), str) or not item["statement"].strip():
                return f"invalid_{key}"
            refs = item.get("evidence_ids")
            if not isinstance(refs, list) or not all(isinstance(ref, str) and ref in allowed[key] for ref in refs):
                return f"invalid_{key}_evidence"
            if not refs and key != "uncertain_items":
                return f"missing_{key}_evidence"
    if not data["image_facts"]:
        return "no_confirmed_image_facts"
    if candidate.kind == "table" and (not isinstance(data.get("rows"), (dict, list)) or not data["rows"]):
        return "missing_rows"
    return None


def packaged(system, parts, params):
    return {"messages": [{"role": "system", "content": system},
                         {"role": "user", "content": parts}], **params}


def text_part(data):
    return {"type": "text", "text": json.dumps(data, ensure_ascii=False)}


def picture(processed, asset, thumbnail):
    data = confined(processed, asset["path"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != asset["sha256"]:
        raise ValueError(f"Image hash mismatch: {asset['path']}")
    if thumbnail:
        with Image.open(BytesIO(data)) as im, BytesIO() as output:
            im.thumbnail((620, 620))
            im.convert("RGB").save(output, "JPEG", quality=82)
            return image_part(output.getvalue(), "image/jpeg")
    return image_part(data)


def parts_for(processed, candidate, thumbnail, slot=None):
    metadata = candidate.metadata()
    if thumbnail:
        metadata["associated_text"] = [
            {"id": item["id"], "text": item["text"][:200]} for item in candidate.context[:2]
        ]
    elif metadata["table_structure"]:
        metadata["table_structure"] = {key: value for key, value in metadata["table_structure"].items()
                                       if key != "simple_table_transcription"}
    parts = [text_part({"id": slot or candidate.id, **metadata})]
    for evidence in candidate.evidence:
        asset = evidence["crop"] or evidence["page_image"]
        if not asset:
            raise ValueError(f"Missing source image: {candidate.id}")
        parts.extend([text_part({"image_evidence_id": evidence["id"],
                                 "region": evidence["bbox"], "footnotes": evidence["footnotes"]}),
                      picture(processed, asset, thumbnail)])
    return parts


class VisionRun:
    def __init__(self, processed, out, base, key, model, review_model, workers, retries, screen_batch, config=None):
        self.processed, self.out = processed, out
        self.base, self.key = base, key
        self.model, self.review_model = model, review_model
        self.workers, self.retries, self.screen_batch = workers, retries, screen_batch
        self.prompts = prompts() if config is None else config
        self.started = timestamp()
        self.run_id = uuid4().hex
        self.attempts = []

    def fingerprint(self, candidate, stage, model, params):
        names = ("value",) if stage == "screen" else (candidate.kind, "evidence")
        return digest([SCHEMA_VERSION, self.base, candidate.snapshot(), stage, model, params,
                       {name: digest(self.prompts[name]) for name in names}])

    def checkpoint(self, candidate, stage, signature):
        return self.out / "items" / candidate.id / stage / (signature + ".json")

    def save(self, candidate, stage, signature, data):
        full = {"schema_version": SCHEMA_VERSION, "signature": signature, "stage": stage,
                "updated_at": timestamp(), **candidate.snapshot(), **data}
        write_json(self.checkpoint(candidate, stage, signature), full)
        return full

    def call(self, stage, model, payload):
        folder = self.out / "receipts" / self.run_id / uuid4().hex
        request_id = folder.relative_to(self.out).as_posix()
        for number in range(self.retries + 1):
            attempt, raw, body = request(self.base, self.key, model, payload)
            event = {**attempt, "request": request_id, "stage": stage, "model": model, "attempt": number + 1}
            self.attempts.append(event)
            write_json(folder / f"{number + 1:02d}.json", {"event": event, "response": body,
                       "prompt_hash": digest(payload), "request_model": model})
            if attempt["ok"] or attempt["status"] not in RETRYABLE or number == self.retries:
                return raw, request_id
            time.sleep(min(2 ** (number + 1), 8))

    def screen_one_batch(self, pending, params):
        outcomes, parts, ready = {}, [], []
        for candidate, signature in pending:
            slot = f"S{len(ready) + 1:02}"
            try:
                parts.extend(parts_for(self.processed, candidate, True, slot))
            except (OSError, ValueError) as error:
                outcomes[candidate.id] = self.save(candidate, "screen", signature, {
                    "action": "failed", "grade": None, "reason": str(error),
                })
                continue
            ready.append((slot, candidate, signature))
        if not ready:
            return outcomes
        raw, receipt = self.call("screen", self.model, packaged(self.prompts["value"], parts, params))
        content, _ = parse_object(raw)
        result = decisions(content, {slot for slot, _, _ in ready})
        unresolved = [(candidate, signature) for slot, candidate, signature in ready if slot not in result]
        if raw and unresolved and len(ready) > 1:
            middle = (len(unresolved) + 1) // 2
            for smaller in (unresolved[:middle], unresolved[middle:]):
                if smaller:
                    outcomes.update(self.screen_one_batch(smaller, params))
        for slot, candidate, signature in ready:
            if candidate.id in outcomes:
                continue
            item = result.get(slot) or {
                "grade": None, "action": "review" if raw else "failed",
                "reason": "invalid_or_missing_screen_decision" if raw else "api_call_failed",
            }
            if candidate.kind == "drawing" and item["grade"] == "A" and item["action"] == "skip":
                item = {**item, "action": "review", "reason": "A drawing marked skip: " + item["reason"]}
            if (candidate.table and item["grade"] == "A" and item["action"] == "skip"
                    and (candidate.table["continuation"] or candidate.table["merged"])):
                item = {**item, "action": "review", "reason": "Complex A table marked skip: " + item["reason"]}
            outcomes[candidate.id] = self.save(candidate, "screen", signature, {
                **item, "model": self.model, "receipt": receipt, "screen_slot": slot,
                "prompt_sha256": digest(self.prompts["value"]), "parameters": params,
            })
        return outcomes

    def screen(self, candidates):
        params = {**PARAMS, "max_tokens": 4500, "reasoning_effort": "low"}
        outcomes, pending = {}, []
        for candidate in candidates:
            signature = self.fingerprint(candidate, "screen", self.model, params)
            old = read_json(self.checkpoint(candidate, "screen", signature), {})
            if old and old["action"] != "failed":
                outcomes[candidate.id] = old
                continue
            if candidate.duplicate_of:
                decision = {"grade": "C", "action": "skip", "reason": "exact_image_and_context_duplicate"}
            elif (candidate.table and candidate.table["reviewed_against_page"] and candidate.table["simple_grid"]
                  and not candidate.table["merged"] and not candidate.table["continuation"]):
                decision = {"grade": "B", "action": "skip", "reason": "verified_simple_source_table"}
            else:
                pending.append((candidate, signature))
                continue
            outcomes[candidate.id] = self.save(candidate, "screen", signature, decision)
        batches = [pending[i:i + self.screen_batch] for i in range(0, len(pending), self.screen_batch)]
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            for results in executor.map(lambda batch: self.screen_one_batch(batch, params), batches):
                outcomes.update(results)
        return outcomes

    def enhancement_identity(self, candidate, screening, review):
        stage, model = ("review", self.review_model) if review else ("enhance", self.model)
        params = {**PARAMS, "max_tokens": 12000}
        signature = digest([self.fingerprint(candidate, stage, model, params), screening["signature"],
                            screening["grade"], screening["action"],
                            *([REVIEW_FORMAT_VERSION, screening.get("reason"), screening.get("primary_status")]
                              if review else [])])
        return stage, model, params, signature

    def cached_enhancement(self, candidate, screening, review=False):
        stage, _, _, signature = self.enhancement_identity(candidate, screening, review)
        old = read_json(self.checkpoint(candidate, stage, signature), {})
        if old and old["status"] != "failed":
            return old
        return None

    def enhance(self, candidate, screening, review=False):
        stage, model, params, signature = self.enhancement_identity(candidate, screening, review)
        if old := self.cached_enhancement(candidate, screening, review):
            return old
        identity = {"grade": screening["grade"], "screen_signature": screening["signature"],
                    "model": model, "parameters": params, "prompts": {name: digest(self.prompts[name])
                                                for name in (candidate.kind, "evidence")}}
        try:
            parts = parts_for(self.processed, candidate, False)
        except (OSError, ValueError) as error:
            return self.save(candidate, stage, signature, {**identity, "status": "failed", "reason": str(error)})
        system = self.prompts[candidate.kind] + "\n\n" + self.prompts["evidence"]
        if review:
            parts.insert(0, text_part({"review_reason": screening.get("reason"),
                                       "primary_status": screening.get("primary_status")}))
        raw, receipt = self.call(stage, model, packaged(system, parts, params))
        data, repaired = parse_object(raw, allow_repair=review)
        expected = set(re.findall(r"^- ([a-z_]+)：", self.prompts[candidate.kind], re.M))
        if review and data:
            refs = {item["id"] for item in (*candidate.evidence, *candidate.context)}
            recovered = repair_review_keys(data, expected, refs)
            repaired = repaired or recovered != data
            data = recovered
        issue = check_extraction(candidate, data, expected)
        unlinked = candidate.table and candidate.table["continuation"] and not candidate.table.get("linked_pages")
        return self.save(candidate, stage, signature, {
            **identity, "receipt": receipt, "format_repaired": repaired,
            "verification": "unverified_model_observations",
            "status": ("failed" if not raw else "needs_review" if issue or review or unlinked else "enhanced"),
            "reason": ("api_call_failed" if not raw else issue or
                       ("continuation_not_linked" if unlinked else None) or
                       ("cross_check_requires_confirmation" if review else None)),
            "knowledge": data if issue is None else None,
        })
