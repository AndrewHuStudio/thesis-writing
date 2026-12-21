"""The geometry specialist works with the independent site and programme only."""

from core.runtime import Agent
from tools.group_brief import ALL
from tools.group_design import GENERATE, SELECT

LAYOUT = Agent(
    "layout",
    "Compose floor geometry from the current organization.",
    "group/layout",
    (GENERATE.name, SELECT.name),
    ALL,
    delegated_task_type="layout",
)
