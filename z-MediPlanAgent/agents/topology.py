"""Define the plan topology role for later registration."""

from core.runtime import Agent


TOPOLOGY = Agent(
    name="topology",
    description="Propose and verify spatial relationships and circulation against the confirmed requirements.",
    prompt="topology",
)
