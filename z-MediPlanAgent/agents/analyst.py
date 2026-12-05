"""Define the registered requirements analyst role."""

from core.runtime import Agent


ANALYST = Agent(
    name="analyst",
    description="Research and develop a room program with traceable constraints, design assumptions, and options.",
    prompt="analyst",
)
