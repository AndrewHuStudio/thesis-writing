"""Define the registered plan topology role."""

from core.runtime import Agent


TOPOLOGY = Agent(
    name="topology",
    description="Design and refine spatial relationships, functional organization, and circulation against project requirements.",
    prompt="topology",
)
