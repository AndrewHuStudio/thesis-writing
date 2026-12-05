"""Define the requirements analyst role for later registration."""

from core.runtime import Agent


ANALYST = Agent(
    name="analyst",
    description="Turn project evidence into a traceable room program, constraints, and open requirements.",
    prompt="analyst",
)
