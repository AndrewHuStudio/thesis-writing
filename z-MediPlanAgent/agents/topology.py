"""Define the spatial topology role and its project permissions."""

from agents.topology_completion import TASK_TYPE
from core.runtime import Agent
from tools.design_brief import BRIEF_KEY
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.spatial_topology import TOPOLOGY_KEY
from tools.topology_semantics import READ_TAXONOMY


TOPOLOGY = Agent(
    name="topology",
    description="Design and refine spatial relationships, functional organization, and circulation against project requirements.",
    prompt="topology",
    tools=(READ_TAXONOMY.name, PUBLISH_TOPOLOGY.name),
    read_keys=(BRIEF_KEY, TOPOLOGY_KEY),
    delegated_task_type=TASK_TYPE,
)
