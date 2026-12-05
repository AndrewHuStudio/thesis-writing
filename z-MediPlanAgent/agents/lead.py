"""Define the Lead coordination role and its permissions."""

from core.runtime import Agent
from tools.area import SCHEDULES
from tools.area_report import AREA_REPORT_KEY


LEAD = Agent(
    name="lead",
    description="Coordinate a project goal using project state, verified tools, and available specialists.",
    prompt="lead",
    read_keys=("project", *SCHEDULES, "area_memo", AREA_REPORT_KEY),
    write_keys=("area_memo",),
    delegates=("reviewer",),
)
