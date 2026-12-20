"""Define the spatial topology role and its project permissions."""

from agents.topology_completion import TASK_TYPE
from core.runtime import Agent
from tools.layout18.formal import ORG, ORGANIZE, REPORT
from tools.brief_areas import READ_BRIEF_AREAS
from tools.design_brief import BRIEF_KEY
from tools.design_issues import ISSUES_KEY, REPORT_ISSUE, VERIFY_ISSUE
from tools.professional_knowledge import READ_KNOWLEDGE_EVIDENCE, SEARCH_KNOWLEDGE
from tools.layout07 import ADOPT, KEY as OPTIONS_KEY
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.topology_access_network import PUBLISH_NETWORK
from tools.spatial_topology import TOPOLOGY_KEY
from tools.topology_gcn import TOOL_NAME
from tools.topology_collaboration import COMPARE_BRIEF
from tools.topology_semantics import READ_TAXONOMY


TOPOLOGY = Agent(
    name="topology",
    description="Design and refine spatial relationships, functional organization, and circulation against project requirements.",
    prompt="topology",
    tools=(ORGANIZE.name, READ_TAXONOMY.name, SEARCH_KNOWLEDGE, READ_KNOWLEDGE_EVIDENCE, READ_BRIEF_AREAS,
           PUBLISH_TOPOLOGY.name, PUBLISH_NETWORK.name, ADOPT.name, TOOL_NAME, REPORT_ISSUE, VERIFY_ISSUE, COMPARE_BRIEF),
    read_keys=(BRIEF_KEY, TOPOLOGY_KEY, ISSUES_KEY, OPTIONS_KEY, "project", ORG, REPORT),
    delegated_task_type=TASK_TYPE,
)
