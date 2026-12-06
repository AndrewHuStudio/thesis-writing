"""Define the registered requirements analyst role."""

from core.runtime import Agent
from agents.requirements_completion import TASK_TYPE
from tools.design_brief import BRIEF_KEY, PUBLISH_BRIEF
from tools.design_brief_draft import DRAFT_KEY, PROMOTE_BRIEF, STAGE_BRIEF
from tools.requirements_analysis import REPORT_ANALYSIS


ANALYST = Agent(
    name="analyst",
    description="Analyze outpatient design questions, site conditions and conflicts, or develop and revise a room program.",
    prompt="analyst",
    tools=(REPORT_ANALYSIS.name, PUBLISH_BRIEF.name, STAGE_BRIEF.name, PROMOTE_BRIEF.name),
    read_keys=("project", BRIEF_KEY, DRAFT_KEY),
    delegated_task_type=TASK_TYPE,
)
