"""Task-wide model step accounting shared by every delegated role."""

from uuid import NAMESPACE_URL, uuid5

from .model import encode


DEFAULT_TASK_STEPS = 300
TASK_BUDGET = "task_budget"
ROLE_BUDGET = "role_budget"


def positive_steps(value):
    if type(value) is not int or value < 1:
        raise ValueError("Model step budgets must be positive integers")
    return value


def task_identity(state):
    if state.get("work_id"):
        return state["work_id"]
    # Preserve one identity across resumes of checkpoints made before task budgets.
    return str(uuid5(NAMESPACE_URL, encode([state["task_id"], state.get("task_start", 0)])))


def usage(record):
    if not record:
        return None
    spent = len(record["steps"])
    return {"limit": record["limit"], "used": spent, "remaining": record["limit"] - spent}


class TaskBudget:
    def __init__(self, store, default_limit=DEFAULT_TASK_STEPS):
        self.store = store
        self.default_limit = positive_steps(default_limit)

    def inspect(self, state):
        return usage(self.store.execution_record(task_identity(state)))

    def claim(self, state):
        choice = encode([state["task_id"], state["turn_id"], state["steps"]])

        def claim_step(record):
            if record is None:
                record = {"limit": state.get("task_step_limit", self.default_limit), "steps": [], "grants": {}}
            if choice in record["steps"]:
                return record, (True, usage(record))
            if usage(record)["remaining"] == 0:
                return record, (False, usage(record))
            updated = record | {"steps": [*record["steps"], choice]}
            return updated, (True, usage(updated))

        return self.store.execution_record(task_identity(state), claim_step)

    def extend(self, state, steps):
        steps = positive_steps(steps)
        pause = state["turn_id"]

        def grant(record):
            if record is None:
                raise ValueError("No cumulative budget has been recorded for this task")
            previous = record["grants"].get(pause)
            if previous is not None:
                if previous != steps:
                    raise ValueError("This pause already received a different budget extension")
                return record, usage(record)
            if usage(record)["remaining"]:
                raise ValueError("Only an exhausted task budget can be extended")
            updated = record | {"limit": record["limit"] + steps, "grants": record["grants"] | {pause: steps}}
            return updated, usage(updated)

        return self.store.execution_record(task_identity(state), grant)
