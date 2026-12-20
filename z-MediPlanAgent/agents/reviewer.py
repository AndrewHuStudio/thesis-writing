"""Define the plan review role and its current permissions."""

from core.runtime import Agent
from tools.layout18.formal import ORG
from tools.layout_contract import CURRENT_KEYS, LAYOUT_KEY
from tools.reviewer.recheck import COMPARE_FLOORS
from tools.reviewer.publication import FIND_ISSUES, REPORT_KEY, REVIEW_FLOOR
from tools.area import SCHEDULES
from tools.area_report import AREA_REPORT_KEY, PUBLISH_AREA_REVIEW


REVIEWER = Agent(
    name="reviewer",
    description="Review net area (schedules) or measured journeys on a current floor (floor_revision).",
    prompt="reviewer",
    tools=("check_area", PUBLISH_AREA_REVIEW.name, REVIEW_FLOOR.name, FIND_ISSUES, COMPARE_FLOORS),
    read_keys=(*CURRENT_KEYS, LAYOUT_KEY, REPORT_KEY, ORG, *SCHEDULES, AREA_REPORT_KEY),
    delegated_task_type="review",
    parallel_tools=("check_area",),
)
