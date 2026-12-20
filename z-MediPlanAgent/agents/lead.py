"""Define the Lead coordination role and its permissions."""

from core.runtime import Agent
from tools.layout18.formal import ORG, STUDY
from tools.area import SCHEDULES
from tools.area_report import AREA_REPORT_KEY
from tools.brief_areas import READ_BRIEF_AREAS
from tools.design_brief import BRIEF_KEY
from tools.design_issues import ISSUES_KEY
from tools.layout_contract import LAYOUT_KEY
from tools.reviewer.recheck import COMPARE_FLOORS
from tools.reviewer.publication import FIND_ISSUES, REPORT_KEY
from tools.layout07 import KEY as OPTIONS_KEY
from tools.layout_tools import MEASURE, STUDY_KEY
from tools.spatial_topology import TOPOLOGY_KEY


LEAD = Agent(
    name="lead",
    description="Coordinate a project goal using project state, verified tools, and available specialists.",
    prompt="lead",
    tools=(READ_BRIEF_AREAS, MEASURE, FIND_ISSUES, COMPARE_FLOORS),
    read_keys=("project", *SCHEDULES, "area_memo", AREA_REPORT_KEY, BRIEF_KEY, TOPOLOGY_KEY, ISSUES_KEY,
               STUDY_KEY, LAYOUT_KEY, OPTIONS_KEY, REPORT_KEY, ORG, STUDY),
    write_keys=("area_memo",),
    delegates=("reviewer", "analyst", "topology", "layout"),
)
