"""Explicit historical assembly for recorded Layout research and crash regressions only."""

from agents.general import assemble, Runtime
from mediplan import load_prompt, ROLE_STEP_BUDGETS


class ReplayRuntime(Runtime):
    research_replay = True


def mediplan(model, store, **options):
    return assemble(
        model,
        store,
        load_prompt=load_prompt,
        budgets=ROLE_STEP_BUDGETS,
        runtime_type=ReplayRuntime,
        **options,
    )
