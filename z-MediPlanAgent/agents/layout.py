"""Define the plan layout role for later registration."""

from core.runtime import Agent


LAYOUT = Agent(
    name="layout",
    description="Generate plan geometry from confirmed topology and document constraints and measured deviations.",
    prompt="layout",
)
