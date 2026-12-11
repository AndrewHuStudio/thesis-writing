"""Define Layout's read permissions while plan design remains offline."""

from core.runtime import Agent
from tools.layout_contract import CURRENT_KEYS, LAYOUT_KEY


LAYOUT = Agent(
    name="layout",
    description="Develop and iteratively repair plan geometry using confirmed topology and measured feedback.",
    prompt="layout",
    read_keys=(*CURRENT_KEYS, LAYOUT_KEY),
)
