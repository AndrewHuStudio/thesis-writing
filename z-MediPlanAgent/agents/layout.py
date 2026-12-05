"""Define the registered plan layout role."""

from core.runtime import Agent


LAYOUT = Agent(
    name="layout",
    description="Develop and iteratively repair plan geometry using confirmed topology and measured feedback.",
    prompt="layout",
)
