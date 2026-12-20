"""Define the registered requirements analyst role."""

from agents.requirements_completion import TASK_TYPE
from core.runtime import Agent
from tools.ground_program import PROGRAM, PROPOSE_SITE
from tools.brief_areas import READ_BRIEF_AREAS
from tools.design_brief import BRIEF_KEY
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, DRAFT_KEY, PUBLISH_BRIEF, UPDATE_BRIEF_DRAFT
from tools.design_issues import ISSUES_KEY
from tools.professional_knowledge import READ_KNOWLEDGE_EVIDENCE, SEARCH_KNOWLEDGE
from tools.read_brief_draft import READ_BRIEF_DRAFT
from tools.requirements_analysis import REPORT_ANALYSIS
from tools.web_search import WEB_SEARCH


ANALYST = Agent(
    name="analyst",
    description="Analyze, draft and revise requirements. For Layout18 use operation=program to publish a linked brief.",
    prompt="analyst",
    tools=(REPORT_ANALYSIS.name, CREATE_BRIEF_DRAFT.name, READ_BRIEF_DRAFT, UPDATE_BRIEF_DRAFT.name, PUBLISH_BRIEF.name,
           READ_BRIEF_AREAS, PROGRAM.name, PROPOSE_SITE.name,
           SEARCH_KNOWLEDGE, READ_KNOWLEDGE_EVIDENCE, WEB_SEARCH),
    read_keys=("project", BRIEF_KEY, DRAFT_KEY, ISSUES_KEY),
    delegated_task_type=TASK_TYPE,
)
