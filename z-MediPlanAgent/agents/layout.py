"""Define controlled layout study, issue and delivery permissions."""

from core.runtime import Agent
from tools.reviewer.recheck import COMPARE_FLOORS
from tools.reviewer.publication import FIND_ISSUES
from tools.layout18.formal import ORG, STUDY, REPORT, GENERATE, SELECT, RECONSIDER, INSPECT as GROUND_INSPECT
from tools.design_issues import ISSUES_KEY
from tools.layout_contract import CURRENT_KEYS, LAYOUT_KEY
from tools.layout_network.tool import NETWORK_KEY, REBUILD
from tools.layout07 import EXPLORE, REALIZE, KEY as OPTIONS_KEY
from tools.layout_tools import INSPECT, LAYOUT_TOOLS, MEASURE, STUDY_KEY


LAYOUT = Agent(
    name="layout",
    description="Develop and iteratively repair plan geometry using confirmed topology and measured feedback.",
    prompt="layout",
    tools=(*(tool.name for tool in LAYOUT_TOOLS), INSPECT, MEASURE, REBUILD.name, EXPLORE.name, REALIZE.name,
           GENERATE.name, SELECT.name, RECONSIDER, GROUND_INSPECT, FIND_ISSUES, COMPARE_FLOORS),
    read_keys=(*CURRENT_KEYS, LAYOUT_KEY, STUDY_KEY, ISSUES_KEY, NETWORK_KEY, OPTIONS_KEY, ORG, STUDY, REPORT),
    delegated_task_type="layout",
)
