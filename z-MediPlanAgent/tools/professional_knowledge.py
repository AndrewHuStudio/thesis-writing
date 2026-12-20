"""Core Tool adapters for the read-only MediPlan Knowledge Service."""

from core.tools import SHORT_TEXT, Tool, object_schema
from knowledge.retrieval.lexical import identifiers
from knowledge.retrieval.search import KINDS, SOURCE_TYPES
from knowledge.service import KnowledgeService
from tools.knowledge_evidence import (DOCUMENT_VERSION, EVIDENCE_ID, PAGE, READ_KNOWLEDGE_EVIDENCE,
                                      RECORD_ID, available_references)

SEARCH_KNOWLEDGE = "search_professional_knowledge"


def knowledge_tools(service: KnowledgeService, *, local_only=False):
    def search_records(args):
        query = args["query"]
        kind = args.get("kind", "any")
        source_type = args.get("source_type", "any")
        return service.search(
            query,
            kind=None if kind == "any" else kind,
            source_type=None if source_type == "any" else source_type,
            identifier=query if args.get("strict_reference") and identifiers(query) else None,
            normative=args.get("normative", False),
            limit=args.get("limit", 4),
            lexical_only=local_only or args.get("lexical_only", False),
        )

    lookup = Tool(
        SEARCH_KNOWLEDGE,
        "Search outpatient references by title and topic. Use strict_reference for one exact clause/table "
        "number, normative for pinned editions, lexical_only for local search. Scores are relevance only. "
        "Verify values, conditions and figures with read_knowledge_evidence.",
        object_schema(
            query=SHORT_TEXT | {"maxLength": 600},
            kind={"enum": ["any", *KINDS], "description": "Use any for planning or mixed evidence."},
            source_type={"enum": ["any", *SOURCE_TYPES], "description": "Use any unless searching one source category, "
                         "such as books for a named book."},
            strict_reference={"type": "boolean", "description": "True only for a literal reference number in query, "
                              "such as GB 51039-2014 第5.7.3A条, 表 6.4.1 or R1010125."},
            normative={"type": "boolean", "description": "Limit to eligible pinned normative clauses."},
            lexical_only={"type": "boolean", "description": "Use local keyword retrieval only. Defaults to hybrid when configured."},
            limit={"type": "integer", "minimum": 1, "maximum": 6},
        ) | {"required": ["query"]},
        search_records, observation=True,
    )
    def read_evidence(args):
        result = service.read_evidence(**args)
        if result.get("reason") == "page_or_region_not_linked_to_record":
            return result | {
                "message": "Unit IDs are not evidence IDs. Retry this same record without page or region filters.",
                "retry_arguments": {"record_id": args["record_id"], "page": None,
                                    "evidence_id": None, "version_sha256": args.get("version_sha256")},
            }
        references = available_references(result)
        return result | {"evidence_references": references} if references else result

    evidence = Tool(
        READ_KNOWLEDGE_EVIDENCE,
        "Start with record_id only. For specific evidence copy its complete reference. Cite title, edition, "
        "PDF page and clause. Verify drawings from source images. Model observations are provisional. "
        "On locator mismatch use retry_arguments.",
        object_schema(
            record_id=RECORD_ID,
            page=PAGE | {"type": ["integer", "null"], "description": "Physical PDF page from the result."},
            evidence_id=EVIDENCE_ID | {"type": ["string", "null"],
                                       "description": "Actual region ID from a prior evidence read; otherwise null."},
            version_sha256=DOCUMENT_VERSION | {"type": ["string", "null"]},
        ) | {"required": ["record_id"]},
        read_evidence, observation=True,
    )
    return lookup, evidence
