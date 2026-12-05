"""Define the plan review role and its current permissions."""

from core.runtime import Agent
from tools.area import SCHEDULES
from tools.area_report import AREA_REPORT_KEY, PUBLISH_AREA_REVIEW


REVIEWER = Agent(
    name="reviewer",
    description="Independently review outpatient plan evidence. Currently verifies net area from versioned schedules.",
    prompt="reviewer",
    tools=("check_area", PUBLISH_AREA_REVIEW.name),
    read_keys=("project", *SCHEDULES, AREA_REPORT_KEY),
    delegated_task_type="area_review",
    parallel_tools=("check_area",),
)
