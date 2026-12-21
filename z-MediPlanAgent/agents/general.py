"""Application assembly for pre-site planning, area and conceptual topology."""

from dataclasses import replace
from agents.analyst import ANALYST
from agents.area_completion import AREA_DELIVERY, AREA_ANALYSIS
from agents.lead import LEAD
from agents.requirements_completion import REQUIREMENTS, TASK_TYPE as REQUIREMENTS_TASK
from agents.topology import TOPOLOGY
from agents.topology_completion import TASK_TYPE as TOPOLOGY_TASK, TOPOLOGY_COMPLETION
from core.runtime import Runtime
from knowledge.service import KnowledgeService
from tools.area import AREA_MEMO, area_tool
from tools.brief_areas import read_brief_areas_tool
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF, brief_evidence_rows
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, DRAFT, DRAFT_KEY, PUBLISH_BRIEF, UPDATE_BRIEF_DRAFT
from tools.design_issues import ISSUES, ISSUES_KEY
from tools.professional_knowledge import knowledge_tools
from tools.knowledge_evidence import resume_knowledge_reads, with_knowledge_validation
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.topology_access_network import PUBLISH_NETWORK
from tools.read_brief_draft import read_brief_draft_tool
from tools.requirements_analysis import REPORT_ANALYSIS
from tools.spatial_topology import SPATIAL_TOPOLOGY, TOPOLOGY_KEY
from tools.topology_gcn import predict_access_tool
from tools.topology_collaboration import TOPOLOGY_FEEDBACK, compare_brief_tool
from tools.topology_semantics import READ_TAXONOMY
from tools.web_search import SEARCH_EXTERNAL_CASES
from core.tools import ToolError


COMPLETION_STANDARDS = {
    "area_analysis": AREA_ANALYSIS,
    "area_delivery": AREA_DELIVERY,
    REQUIREMENTS_TASK: REQUIREMENTS,
    TOPOLOGY_TASK: TOPOLOGY_COMPLETION,
}


__all__ = ["Runtime", "COMPLETION_STANDARDS", "assemble"]


def local_research_only(_):
    raise ToolError(
        "external_research_disabled",
        "This run uses local research only. Use local knowledge search.",
        retry_unchanged=False,
    )


def assemble(
    model,
    store,
    *,
    load_prompt,
    budgets,
    runtime_type,
    checkpointer=None,
    knowledge_service=None,
    local_research=False,
    **limits,
):
    if "max_steps" not in limits:
        limits.setdefault("agent_step_budgets", {r.name: budgets[r.name] for r in (LEAD, ANALYST, TOPOLOGY)})
    knowledge_service = knowledge_service if knowledge_service is not None else KnowledgeService()
    brief = with_knowledge_validation(DESIGN_BRIEF, BRIEF_KEY, brief_evidence_rows, knowledge_service)
    topology = with_knowledge_validation(
        SPATIAL_TOPOLOGY, TOPOLOGY_KEY, lambda value: value.get("basis", ()), knowledge_service
    )
    limits.setdefault("assignment_context", resume_knowledge_reads)
    external = (
        replace(SEARCH_EXTERNAL_CASES, run=local_research_only) if local_research else SEARCH_EXTERNAL_CASES
    )
    roles = (LEAD, ANALYST, TOPOLOGY)
    runtime = runtime_type(
        model,
        store,
        roles,
        (
            area_tool(store),
            REPORT_ANALYSIS,
            CREATE_BRIEF_DRAFT,
            read_brief_draft_tool(store),
            read_brief_areas_tool(store),
            UPDATE_BRIEF_DRAFT,
            PUBLISH_BRIEF,
            *knowledge_tools(knowledge_service, local_only=local_research),
            external,
            READ_TAXONOMY,
            PUBLISH_TOPOLOGY,
            PUBLISH_NETWORK,
            predict_access_tool(store),
            *TOPOLOGY_FEEDBACK,
            compare_brief_tool(store),
        ),
        load_prompt=load_prompt,
        artifacts={
            "area_memo": AREA_MEMO,
            BRIEF_KEY: brief,
            DRAFT_KEY: DRAFT,
            TOPOLOGY_KEY: topology,
            ISSUES_KEY: ISSUES,
        },
        completion_standards=COMPLETION_STANDARDS,
        **limits,
    )
    return runtime.graph(LEAD.name, checkpointer=checkpointer)
