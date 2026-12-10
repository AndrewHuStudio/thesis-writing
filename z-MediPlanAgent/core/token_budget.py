"""Persist reserved and measured model tokens in the shared task execution record."""

from .budget import task_identity
from .model import encode


TOKEN_BUDGET = "token_budget"


def token_limit(value):
    if type(value) is not int or value < 1:
        raise ValueError("Token limits must be positive integers")
    return value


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
            if record["limit"] != limit:
                raise ValueError("The persisted cumulative token limit cannot change")
            view = summary(record)
            if view["bound_exceeded"] or amount > view["remaining"] or identifier in record["attempts"]:
                return root, (None, view)
            record = record | {"attempts": record["attempts"] | {identifier: {"reserved": amount}}}
            return root | {"tokens": record}, (identifier, summary(record))

        return self.store.execution_record(task_identity(state), reserve)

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
