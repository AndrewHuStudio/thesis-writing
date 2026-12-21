"""Coordinate programme and topology before a metric site is available."""

from core.runtime import Agent
from tools.area import SCHEDULES
from tools.brief_areas import READ_BRIEF_AREAS
from tools.design_brief import BRIEF_KEY
from tools.design_issues import ISSUES_KEY
from tools.spatial_topology import TOPOLOGY_KEY


LEAD = Agent(
    name="lead",
    description="Coordinate requirements, net area calculations and conceptual topology.",
    prompt="lead",
    tools=(READ_BRIEF_AREAS,),
    read_keys=("project", *SCHEDULES, "area_memo", BRIEF_KEY, TOPOLOGY_KEY, ISSUES_KEY),
    write_keys=("area_memo",),
    delegates=("analyst", "topology"),
)
