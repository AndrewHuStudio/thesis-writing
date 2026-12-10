"""Checkpointed intake and pause handling for graph tasks."""

from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from .budget import TASK_BUDGET, positive_steps
from .token_budget import token_limit


def check_input(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 16_000:
        raise ValueError("Task input must contain 1 to 16000 characters")
    return value


def intake(self, agent, child, state, config: RunnableConfig):
    task_id = state.get("task_id") or config.get("configurable", {}).get("thread_id") or uuid4().hex
    task_type = agent.delegated_task_type if child else state.get("task_type")
    scope = self.completion_scope(task_type, state.get("task_scope"))
    working = state.get("working_context", {})
    requested = state.get("task_step_limit") if child else state.get("task_budget")
    limit = self.task_budget.default_limit if requested is None else positive_steps(requested)
    tokens = state.get("task_token_limit") if child else state.get("task_tokens")
    role_limits = state.get("role_step_limits", self.agent_step_budgets) if child else self.agent_step_budgets
    return {"task_id": task_id, "parent_task_id": state.get("parent_task_id"), "agent": agent.name,
            "work_id": state["work_id"] if child and state.get("work_id") else uuid4().hex,
            "task_step_limit": limit, "task_budget": None, "role_step_limits": role_limits,
            "task_token_limit": token_limit(tokens) if tokens is not None else None, "task_tokens": None,
            "turn_id": uuid4().hex, "status": "running", "stop_reason": None, "result": "", "steps": 0,
            "task_start": len(state.get("messages", ())),
            "working_context": {key: working[key] for key in ("confirmed_requirements", "decisions") if key in working},
            "task_type": None, "task_scope": None, "completion_type": task_type, "completion_scope": scope,
            "completion_result": None, "evidence": state.get("inherited_evidence", []) if child else [],
            "continuations": {}, "inherited_evidence": [],
            "messages": [{"role": "user", "content": check_input(state["goal"])}]}


def wait(self, notify, state):
    cause = state.get("stop_reason")
    pause = {"status": state["status"], "stop_reason": cause, "question": state["result"],
             "task_id": state["task_id"], "budget": self.task_budget.inspect(state)}
    answer = interrupt(pause)
    updates = {}
    extension = answer.get("additional_steps") if isinstance(answer, dict) else None
    if (cause == TASK_BUDGET) != (extension is not None):
        raise ValueError("Authorize additional model steps only when the cumulative task budget is exhausted")
    if isinstance(answer, dict):
        if "task_type" in answer or "task_scope" in answer:
            if state.get("completion_type") is not None:
                raise ValueError("An active task's completion standard cannot be changed")
            task_type = answer.get("task_type")
            updates.update(completion_type=task_type, completion_scope=self.completion_scope(
                task_type, answer.get("task_scope")))
        answer = answer.get("message")
    messages = []
    if state["status"] == "needs_input" or answer:
        messages.append({"role": "user", "content": check_input(answer)})
    if extension is not None:
        usage = self.task_budget.extend(state, extension)
        notify(state, "task_budget_extended", budget=usage, additional_steps=extension)
    return updates | {"messages": messages, "status": "running", "stop_reason": None, "steps": 0,
                      "turn_id": uuid4().hex, "result": ""}
