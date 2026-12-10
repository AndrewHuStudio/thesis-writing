"""Persist reserved and measured model tokens in the shared task execution record."""

from .budget import task_identity
from .model import encode


TOKEN_BUDGET = "token_budget"
INSUFFICIENT_TOKENS = "insufficient_tokens"
MISSING_REQUEST_BOUND = "missing_request_bound"
ATTEMPT_ALREADY_RECORDED = "attempt_already_recorded"
PROVIDER_BOUND_EXCEEDED = "provider_bound_exceeded"


def token_limit(value):
    if type(value) is not int or value < 1:
        raise ValueError("Token limits must be positive integers")
    return value


def token_pause_kind(state):
    return (state.get("pause_detail") or {}).get("kind")


def summary(record):
    attempts = list(record["attempts"].values())
    charged = sum(item.get("actual", item["reserved"]) for item in attempts)
    return {"limit": record["limit"], "charged": charged, "remaining": max(0, record["limit"] - charged),
            "reported": sum(item.get("actual", 0) for item in attempts),
            "unreconciled": sum(item["reserved"] for item in attempts if "actual" not in item),
            "attempts": len(attempts), "bound_exceeded": record.get("bound_exceeded", False)}


class TokenBudget:
    def __init__(self, store):
        self.store = store

    def inspect(self, state):
        root = self.store.execution_record(task_identity(state))
        record = (root or {}).get("tokens")
        if not record and state.get("task_token_limit"):
            record = {"limit": state["task_token_limit"], "attempts": {}}
        return summary(record) if record else None

    def reserve(self, state, attempt, amount):
        limit = state["task_token_limit"]
        identifier = encode([state["task_id"], state["turn_id"], state["steps"], attempt])

        def reserve(root):
            # The model-step claim creates the shared record before any transport call.
            record = root.get("tokens") or {"limit": limit, "attempts": {}}
            if record.get("initial_limit", record["limit"]) != limit:
                raise ValueError("The starting token limit cannot change during the task")
            view = summary(record)
            if view["bound_exceeded"]:
                return root, (None, view | {"reservation_failure": PROVIDER_BOUND_EXCEEDED})
            if identifier in record["attempts"]:
                return root, (None, view | {"reservation_failure": ATTEMPT_ALREADY_RECORDED})
            if amount > view["remaining"]:
                return root, (None, view | {"reservation_failure": INSUFFICIENT_TOKENS})
            record = record | {"attempts": record["attempts"] | {identifier: {"reserved": amount}}}
            return root | {"tokens": record}, (identifier, summary(record))

        return self.store.execution_record(task_identity(state), reserve)

    def extend(self, state, amount):
        amount = token_limit(amount)
        if state.get("stop_reason") != TOKEN_BUDGET or token_pause_kind(state) != INSUFFICIENT_TOKENS:
            raise ValueError("Only an insufficient token allowance can receive a grant")
        pause = state["turn_id"]

        def grant(root):
            if root is None:
                raise ValueError("No cumulative budget has been recorded for this task")
            initial = state["task_token_limit"]
            record = root.get("tokens") or {"limit": initial, "attempts": {}}
            grants = record.get("grants", {})
            if pause in grants:
                if grants[pause] != amount:
                    raise ValueError("This pause already received a different token grant")
                return root, summary(record)
            if record.get("bound_exceeded"):
                raise ValueError("The provider bound must be reconciled before execution can continue")
            record = record | {"initial_limit": initial, "limit": record["limit"] + amount,
                               "grants": grants | {pause: amount}}
            return root | {"tokens": record}, summary(record)

        return self.store.execution_record(task_identity(state), grant)

    def settle(self, state, identifier, usage):
        value = usage.get("total_tokens")
        if (type(value) is not int or
                any(type(usage.get(key)) is not int or usage[key] < 0 for key in ("input_tokens", "output_tokens")) or
                value != usage["input_tokens"] + usage["output_tokens"]):
            return self.inspect(state)

        def settle(root):
            record = root["tokens"]
            attempt = record["attempts"][identifier]
            if "actual" in attempt:
                return root, summary(record)
            attempt = attempt | {"actual": value}
            record = record | {"attempts": record["attempts"] | {identifier: attempt},
                               "bound_exceeded": record.get("bound_exceeded", False) or value > attempt["reserved"]}
            return root | {"tokens": record}, summary(record)

        return self.store.execution_record(task_identity(state), settle)
