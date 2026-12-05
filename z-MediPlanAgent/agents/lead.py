"""Define the Lead coordination role and its permissions."""

from core.runtime import Agent
from tools.area import SCHEDULES


LEAD = Agent(
    name="lead",
    description="Coordinate a project goal using project state, verified tools, and available specialists.",
    prompt="lead",
    read_keys=("project", *SCHEDULES, "area_memo"),
    write_keys=("area_memo",),
    delegates=("reviewer",),
)
