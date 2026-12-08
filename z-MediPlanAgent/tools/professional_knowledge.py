"""Core Tool adapters for the read-only MediPlan Knowledge Service."""

from core.tools import SHORT_TEXT, Tool, object_schema
from knowledge.retrieval.lexical import identifiers
from knowledge.retrieval.search import KINDS, SOURCE_TYPES
from knowledge.service import KnowledgeService
from tools.knowledge_evidence import (DOCUMENT_VERSION, EVIDENCE_ID, PAGE, READ_KNOWLEDGE_EVIDENCE,
                                      RECORD_ID, available_references)

SEARCH_KNOWLEDGE = "search_professional_knowledge"


def knowledge_tools(service: KnowledgeService):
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
        )

    lookup = Tool(
        SEARCH_KNOWLEDGE,
        "Search local medical architecture references for outpatient planning, briefs and topology. "
        "Use natural language for standards, room programs and equipment, plan examples, spatial relationships "
        "or staff, patient and service circulation. Put source titles and any reference numbers in query. "
        "Use any for kind and source_type unless a single category is needed. Set strict_reference only when "
        "query contains a standard, clause, table or room number that must match exactly. Use normative for "
        "transcribed clauses in pinned editions. Results carry source, edition, PDF pages and record IDs. "
        "Match scores rank relevance. Read the evidence when an exact requirement, value or drawing matters.",
        object_schema(
            query=SHORT_TEXT | {"maxLength": 600},
            kind={"enum": ["any", *KINDS], "description": "Use any for planning or mixed evidence."},
            source_type={"enum": ["any", *SOURCE_TYPES], "description": "Use any unless searching one source category, "
                         "such as books for a named book."},
            strict_reference={"type": "boolean", "description": "True only for a literal reference number in query, "
                              "such as GB 51039-2014 第5.7.3A条, 表 6.4.1 or R1010125."},
            normative={"type": "boolean", "description": "Limit to eligible pinned normative clauses."},
            limit={"type": "integer", "minimum": 1, "maximum": 6},
        ) | {"required": ["query"]},
        search_records,
    )
    def read_evidence(args):
        result = service.read_evidence(**args)
        references = available_references(result)
        return result | {"evidence_references": references} if references else result

    evidence = Tool(
        READ_KNOWLEDGE_EVIDENCE,
        "Read evidence for a record from search_professional_knowledge by copying record_id. Select a physical "
        "PDF page for original transcription, caption, image crop or page link. To reread adopted work, pass "
        "the stored reference (including document hash and evidence_id) without a new search. "
        "Visual observations are labeled as model observations. Cite the source title, edition, PDF page "
        "and any relevant figure, table or clause; rely on image links for checking exact drawing values.",
        object_schema(
            record_id=RECORD_ID,
            page=PAGE | {"type": ["integer", "null"], "description": "Physical PDF page from the result."},
            evidence_id=EVIDENCE_ID, version_sha256=DOCUMENT_VERSION,
        ) | {"required": ["record_id"]},
        read_evidence,
    )
    return lookup, evidence
