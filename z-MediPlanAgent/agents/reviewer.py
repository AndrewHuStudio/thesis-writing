"""Define the plan review role and its current permissions."""

from core.runtime import Agent
from tools.area import SCHEDULES


REVIEWER = Agent(
    name="reviewer",
    description="Independently review outpatient plan evidence. Currently verifies net area from versioned schedules.",
    prompt="reviewer",
    tools=("check_area",),
    read_keys=("project", *SCHEDULES),
    delegated_task_type="area_review",
)
