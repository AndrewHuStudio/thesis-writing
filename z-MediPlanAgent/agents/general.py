"""Application assembly for programme, area, legacy records and measured-layout tools."""

from functools import partial
from dataclasses import replace
from agents.analyst import ANALYST
from agents.decision_context import DecisionModel
from agents.area_completion import AREA_DELIVERY, AREA_REVIEW
from agents.layout import LAYOUT
from agents.layout_completion import DELIVERY
from agents import ground_completion
from agents.project_context import project_context
from agents.lead import LEAD
from agents.requirements_completion import REQUIREMENTS, TASK_TYPE as REQUIREMENTS_TASK
from agents.reviewer import REVIEWER
from agents.review_completion import REVIEW, FLOOR_REVIEW
from tools.reviewer.recheck import comparison_tool
from tools.reviewer.publication import REPORT, REPORT_KEY, REVIEW_FLOOR, issue_tool
from agents.topology import TOPOLOGY
from agents.topology_completion import TASK_TYPE as TOPOLOGY_TASK
from agents.commission import DesignRuntime as Runtime
from knowledge.service import KnowledgeService
from tools.area import AREA_MEMO, area_tool
from tools.ground_program import PROGRAM, PROJECT_SITE, PROPOSE_SITE
from tools.area_report import AREA_REPORT, AREA_REPORT_KEY, PUBLISH_AREA_REVIEW
from tools.brief_areas import read_brief_areas_tool
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF, brief_evidence_rows
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, DRAFT, DRAFT_KEY, PUBLISH_BRIEF, UPDATE_BRIEF_DRAFT
from tools.design_issues import ISSUES, ISSUES_KEY
from tools.professional_knowledge import knowledge_tools
from tools.knowledge_evidence import resume_knowledge_reads, with_knowledge_validation
from tools.layout_contract import LAYOUT_KEY
from tools.layout18.formal import (
    FORMAL_FLOOR,
    ORG,
    ORGANIZATION,
    STUDY as GROUND_STUDY,
    STUDY_SPEC,
    ground_tools,
)
from tools.layout_network.tool import NETWORK_KEY, REBUILD, STUDY as NETWORK_STUDY
from tools.layout07 import EXPLORE, ADOPT, REALIZE, OPTIONS, KEY as OPTIONS_KEY
from tools.layout_tools import layout_tools, STUDY_KEY, STUDY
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
    "area_review": AREA_REVIEW,
    "area_delivery": AREA_DELIVERY,
    REQUIREMENTS_TASK: REQUIREMENTS,
    TOPOLOGY_TASK: ground_completion.TOPOLOGY,
    "ground_delivery": ground_completion.DELIVERY,
    "review": REVIEW,
    "floor_review": FLOOR_REVIEW,
    "layout": ground_completion.LAYOUT,
    "plan_delivery": DELIVERY,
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
        limits.setdefault("agent_step_budgets", budgets)
    knowledge_service = knowledge_service if knowledge_service is not None else KnowledgeService()
    brief = with_knowledge_validation(DESIGN_BRIEF, BRIEF_KEY, brief_evidence_rows, knowledge_service)
    topology = with_knowledge_validation(
        SPATIAL_TOPOLOGY, TOPOLOGY_KEY, lambda value: value.get("basis", ()), knowledge_service
    )
    limits.setdefault("assignment_context", resume_knowledge_reads)
    external = (
        replace(SEARCH_EXTERNAL_CASES, run=local_research_only) if local_research else SEARCH_EXTERNAL_CASES
    )
    roles = (LEAD, ANALYST, TOPOLOGY, LAYOUT, REVIEWER)
    limits.setdefault(
        "task_context",
        partial(project_context, store, {role.name: role for role in roles}, standards=COMPLETION_STANDARDS),
    )
    if model is not None and not isinstance(model, DecisionModel):
        model = DecisionModel(model)
    runtime = runtime_type(
        model,
        store,
        roles,
        (
            area_tool(store),
            PUBLISH_AREA_REVIEW,
            REVIEW_FLOOR,
            issue_tool(store),
            comparison_tool(store),
            REPORT_ANALYSIS,
            PROGRAM,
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
            *layout_tools(store),
            REBUILD,
            EXPLORE,
            ADOPT,
            REALIZE,
            *ground_tools(store),
            PROPOSE_SITE,
        ),
        load_prompt=load_prompt,
        artifacts={
            "area_memo": AREA_MEMO,
            AREA_REPORT_KEY: AREA_REPORT,
            BRIEF_KEY: brief,
            DRAFT_KEY: DRAFT,
            TOPOLOGY_KEY: topology,
            ISSUES_KEY: ISSUES,
            LAYOUT_KEY: FORMAL_FLOOR,
            STUDY_KEY: STUDY,
            NETWORK_KEY: NETWORK_STUDY,
            ORG: ORGANIZATION,
            GROUND_STUDY: STUDY_SPEC,
            "project": PROJECT_SITE,
            OPTIONS_KEY: OPTIONS,
            REPORT_KEY: REPORT,
        },
        completion_standards=COMPLETION_STANDARDS,
        **limits,
    )
    return runtime.graph(LEAD.name, checkpointer=checkpointer)
