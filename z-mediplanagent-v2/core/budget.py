"""Admission and task budgets are separate from design completion."""
from .data import Denied, decode, require


class PauseRequested(Denied):
    """Only raised between requests, before another physical debit."""

    def __init__(self, reason, *, trigger=None):
        self.reason = reason
        self.trigger = trigger
        super().__init__("limit_reached" if reason == "admission_limit" else reason)


def validate_limits(limit, task_limit=None, token_pause=None, *, autonomous=False):
    # SQLite integer range, not a workflow or model-turn threshold.
    require(type(autonomous) is bool, "invalid_scope")
    require(autonomous or limit is not None or token_pause is not None, "invalid_limit")
    for value in (limit, task_limit, token_pause):
        if value is not None:
            require(type(value) is int and 0 < value < 2**63, "invalid_limit")


def check_usage(db, decision, threshold):
    if threshold is None:
        return
    used = 0
    for row, in db.execute("""SELECT s.summary FROM debits d LEFT JOIN attempt_steps s
            ON s.job=d.job AND s.sequence=d.sequence WHERE d.decision=?""", (decision,)):
        usage = decode(row).get("usage") if row else None
        if not usage or "total_tokens" not in usage:
            raise PauseRequested("usage_unknown")
        used += usage["total_tokens"]
        if used >= threshold:
            raise PauseRequested("token_pause")
