"""Register the Lead and the first implemented capability of the reviewer."""

from pathlib import Path

from core.runtime import Agent, Runtime
from tools.area import SCHEDULES, area_tool


PROMPTS = Path(__file__).resolve().parents[1] / "prompts"


def load_prompt(name):
    return "\n\n".join((PROMPTS / f"{key}.md").read_text(encoding="utf-8-sig").strip()
                       for key in ("runtime", name))


AREA_REVIEW = Agent(
    name="area_review",
    description="Independently verify the net floor area and report invalid or incomplete schedule data.",
    prompt="reviewer",
    tools=("check_area",),
    read_keys=("project", *SCHEDULES),
)

LEAD = Agent(
    name="lead",
    description="Coordinate a project goal using project state, verified tools, and available specialists.",
    prompt="lead",
    tools=("check_area",),
    read_keys=("project", *SCHEDULES, "area_memo"),
    write_keys=("area_memo",),
    delegates=("area_review",),
)


def mediplan(model, store, *, checkpointer=None, **limits):
    runtime = Runtime(model, store, (LEAD, AREA_REVIEW), (area_tool(store),), load_prompt=load_prompt, **limits)
    return runtime.graph("lead", checkpointer=checkpointer)
