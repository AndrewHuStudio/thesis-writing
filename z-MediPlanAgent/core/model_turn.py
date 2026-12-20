"""Send a prepared request and account for each transport attempt."""

from collections import Counter
from time import sleep

from langsmith import trace, tracing_context

from .context import PROTOCOL_REMINDER, prepare_context, task_boundary
from .model import ModelError, decode, encode
from .repeated_calls import visible_observations
from .token_budget import (ATTEMPT_ALREADY_RECORDED, INSUFFICIENT_TOKENS, MISSING_REQUEST_BOUND,
                           PROVIDER_BOUND_EXCEEDED, TOKEN_BUDGET)


TOKEN_STOP_MESSAGES = {
    INSUFFICIENT_TOKENS: "The current token allowance cannot cover another model attempt.",
    MISSING_REQUEST_BOUND: "This model has no verified per-request token bound.",
    ATTEMPT_ALREADY_RECORDED: "This model attempt already has a reservation. Reconcile the saved attempt before continuing.",
    PROVIDER_BOUND_EXCEEDED: "Provider usage exceeded its declared request bound.",
}


def token_usage(usage):
    keys = {"prompt_tokens": "input_tokens", "completion_tokens": "output_tokens", "total_tokens": "total_tokens"}
    return {name: usage[key] for key, name in keys.items() if usage and type(usage.get(key)) is int}


def stop_tokens(emit, state, budget, kind, *, reservation=None):
    reason = TOKEN_STOP_MESSAGES[kind]
    detail = {"kind": kind}
    if reservation is not None:
        detail["required_reservation"] = reservation
    emit(state, "token_budget_stopped", token_budget=budget, reason=reason, stop_reason=TOKEN_BUDGET,
         pause_detail=detail)
    return {"status": "limit_reached", "stop_reason": TOKEN_BUDGET, "result": reason, "pause_detail": detail}


def request_sizes(messages, tools):
    """Use the same message/definition convention as saved performance profiles."""
    parts = Counter()
    for row in messages:
        role = row["role"]
        if role == "tool":
            role += "/" + decode(row["content"]).get("tool", "?")
        parts[role] += len(encode(row).encode())
    parts["definitions"] = len(encode(tools).encode())
    parts["request"] = len(encode([messages, tools]).encode())
    return dict(parts)


def prepare_turn(model, state, system, tools, read_keys, scope, maximum):
    definitions = [tool.definition() for tool in tools.values()]
    history = state["messages"]
    start = state["task_start"] if "task_start" in state else task_boundary(history, state["goal"])
    budget_for = getattr(model, "history_budget", None)
    prepared = prepare_context(system, history, definitions, task_start=start, read_keys=read_keys,
                               publishing_tools={tool.name for tool in tools.values() if tool.publishes},
                               scope=scope, working=state.get("working_context"),
                               history_bytes=budget_for(state, maximum) if budget_for else maximum,
                               project_history=getattr(model, "project_history", None))
    messages = prepared.messages
    if project := getattr(model, "project_request", None):
        messages, definitions = project(messages, definitions)
    parts = request_sizes(messages, definitions)
    body = (model.request_body(messages, definitions) if hasattr(model, "request_body")
            else {"messages": messages, "tools": definitions})
    last = max((i for i, row in enumerate(messages) if row.get("tool_calls")), default=len(messages))
    historical = sum(len(encode(m).encode()) for m in messages[:last] if m["role"] == "tool")
    metrics = {"context_original_bytes": prepared.original_bytes, "context_bytes": len(encode(body).encode()),
               "historical_receipt_bytes": historical,
               "context_previewed_receipts": prepared.previewed_receipts,
               "context_compacted_messages": prepared.compacted_messages, "request_parts": parts}
    return messages, definitions, metrics


def complete_turn(runtime, state, messages, definitions, metadata, budget, emit):
    model = runtime.model
    model_name = getattr(model, "name", type(model).__name__)
    metadata = metadata | {"ls_provider": getattr(model, "provider", "custom"),
                           "ls_model_name": model_name, "ls_model_type": "chat"}
    for attempt in (1, 2):
        reservation = None
        token_account = None
        if state.get("task_token_limit"):
            amount = getattr(model, "token_reservation", None)
            if type(amount) is not int or amount < 1:
                return stop_tokens(emit, state, runtime.token_budget.inspect(state),
                                   MISSING_REQUEST_BOUND)
            reservation, token_account = runtime.token_budget.reserve(state, attempt, amount)
            if reservation is None:
                kind = token_account["reservation_failure"]
                return stop_tokens(emit, state, token_account, kind, reservation=amount)
        repeated = metadata["historical_receipt_bytes"]
        if attempt > 1:
            repeated = sum(n for k, n in metadata["request_parts"].items() if k.startswith("tool/"))
        emit(state, "model_request", attempt=attempt, request_parts=metadata["request_parts"],
             context_bytes=metadata["context_bytes"], historical_receipt_bytes=repeated)
        streamed = False

        def publish(text):
            nonlocal streamed
            streamed = True
            emit(state, "model_text", text=text, provisional=True, attempt=attempt)

        try:
            fields = metadata | {"attempt": attempt}
            if reservation:
                fields["token_reservation"] = amount
            with tracing_context(metadata=fields), trace(
                name=model_name, run_type="llm", inputs={"messages": messages, "tools": definitions}
            ) as span:
                send = getattr(model, "complete_prepared", model.complete)
                reply = send(messages, definitions, publish)
                message = {key: value for key, value in reply.items() if key != "usage"}
                raw_usage = reply.get("usage")
                raw_usage = raw_usage if isinstance(raw_usage, dict) else {}
                usage = token_usage(raw_usage)
                cache = raw_usage.get("prompt_cache_hit_tokens")
                if type(cache) is not int or not 0 <= cache <= usage.get("input_tokens", -1):
                    cache = None
                traced_usage = usage | ({"input_token_details": {"cache_read": cache}}
                                        if type(cache) is int else {})
                span.end(outputs={"message": message, **({"usage_metadata": traced_usage} if traced_usage else {})})
        except ModelError as error:
            retry = error.retryable and not streamed and attempt == 1
            trace_budget = {"token_budget": token_account} if reservation else {}
            emit(state, "model_failed", message=str(error), retrying=retry, attempt=attempt, **trace_budget)
            if retry:
                sleep(runtime.retry_delay)
                continue
            return {"status": "failed", "stop_reason": "model_error",
                    "result": str(error), "steps": state["steps"] + 1}
        if reservation:
            token_account = runtime.token_budget.settle(state, reservation, usage)
        trace_budget = {"token_budget": token_account} if reservation else {}
        if type(cache) is int:
            trace_budget["cache_read_tokens"] = cache
        emit(state, "model_finished", model=model_name, usage=usage, attempt=attempt, budget=budget, **trace_budget)
        if token_account and token_account["bound_exceeded"]:
            return stop_tokens(emit, state, token_account, PROVIDER_BOUND_EXCEEDED, reservation=amount)
        updates = [message]
        if not message.get("tool_calls"):
            updates.append({"role": "user", "content": PROTOCOL_REMINDER})
        return {"messages": updates, "steps": state["steps"] + 1,
                "active_observations": visible_observations(messages)}
