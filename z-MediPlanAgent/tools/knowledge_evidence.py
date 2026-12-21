"""Carry adopted knowledge in artifacts and expose previously read sources on resume."""

from dataclasses import replace

from core.tools import SHORT_TEXT, ToolError, object_schema


DOCUMENT_VERSION = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
RECORD_ID = SHORT_TEXT | {"maxLength": 200}
EVIDENCE_ID = SHORT_TEXT | {"maxLength": 200}
PAGE = {"type": "integer", "minimum": 1}
REFERENCE = object_schema(record_id=RECORD_ID, version_sha256=DOCUMENT_VERSION, page=PAGE, evidence_id=EVIDENCE_ID)
SUPPORT = ("source_excerpt", "source_image", "model_observation")
ADOPTED_EVIDENCE = {
    "type": "array", "maxItems": 8, "uniqueItems": True,
    "items": object_schema(reference=REFERENCE, support={"enum": list(SUPPORT)},
                           finding=SHORT_TEXT | {"maxLength": 600},
                           application=SHORT_TEXT | {"maxLength": 600},
                           limitations=SHORT_TEXT | {"maxLength": 600}),
    "description": "Record the finding in your own words, how it informs this item in this project, and its "
                   "applicability conditions or limitations. Copy the reference and its supported evidence type "
                   "from read_knowledge_evidence. A model observation is provisional evidence.",
}
READ_KNOWLEDGE_EVIDENCE = "read_knowledge_evidence"


def reference_key(reference):
    return tuple(reference[key] for key in REFERENCE["properties"])


def available_references(data):
    if data.get("status") not in {"ok", "partial"}:
        return []
    excerpts = {(row["page"], row["evidence_id"]) for row in data["source_excerpts"]}
    observed = {identifier for row in data["visual_observations"] for identifier in row["evidence_ids"]}
    references = []
    for row in data["locations"]:
        page, evidence_id = row["page"], row["evidence_id"]
        if not evidence_id:
            continue
        kinds = []
        if (page, evidence_id) in excerpts:
            kinds.append("source_excerpt")
        if any(row.get(kind, {}).get("available") for kind in ("page_image", "crop")):
            kinds.append("source_image")
        if evidence_id in observed:
            kinds.append("model_observation")
        if kinds:
            references.append({"reference": {"record_id": data["record_id"],
                                             "version_sha256": data["source"]["version_sha256"],
                                             "page": page, "evidence_id": evidence_id},
                               "available_support": kinds})
    return references


def with_knowledge_validation(artifact, key, item_rows, service):
    def validate(value, read):
        artifact.validate(value, read)
        _, old = read([key])[key]

        def references(document):
            return {(reference_key(entry["reference"]), entry["support"]): entry["reference"]
                    for row in item_rows(document) for entry in row.get("knowledge_evidence", ())}

        current = references(value)
        new = current.keys() - references(old or {}).keys()
        resolved = {}
        for identity, support in sorted(new):
            reference = current[(identity, support)]
            if identity not in resolved:
                result = service.read_evidence(**reference)
                resolved[identity] = next((item["available_support"] for item in available_references(result)
                                           if item["reference"] == reference), ())
            if support not in resolved[identity]:
                raise ToolError("invalid_knowledge_evidence", "Read the exact document version and location "
                                "before adopting the evidence, and use its reported support type",
                                affected_entities=(reference["record_id"], reference["evidence_id"]))

    return replace(artifact, validate=validate)


def resume_knowledge_reads(state, assignment):
    if assignment["agent"] not in {"analyst", "topology"}:
        return {}
    ancestors = set()
    source = assignment.get("resume_from")
    # Fresh retry after a transport failure. Only citations from this commission, no rights or publications.
    if not source and assignment["agent"] == "analyst" and assignment.get("task_scope", {}).get("operation") in ("draft", "revise"):
        for task, prior in reversed(state.get("continuations", {}).items()):
            if prior["agent"] == "analyst" and prior["scope"] == assignment["task_scope"]:
                if prior["status"] == "failed":
                    source = task
                break
    if not source:
        return {}
    while source and source not in ancestors:
        ancestors.add(source)
        source = state.get("continuations", {}).get(source, {}).get("resume_from")
    reads = {}
    for row in reversed(state.get("evidence", ())):
        receipt = row["receipt"]
        if row["task_id"] not in ancestors or row["tool"] != READ_KNOWLEDGE_EVIDENCE or not receipt["ok"]:
            continue
        response = receipt["data"]
        for item in response.get("evidence_references") or available_references(response):
            key = reference_key(item["reference"])
            reads.setdefault(key, item | {"source_title": response["source"]["title"][:180],
                                           "section": response["title"][:180]})
            if len(reads) == 6:
                return {"prior_knowledge_reads": list(reads.values())}
    return {"prior_knowledge_reads": list(reads.values())} if reads else {}
