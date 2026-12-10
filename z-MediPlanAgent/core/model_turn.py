"""Send a prepared request and account for each transport attempt."""

from time import sleep

from langsmith import trace, tracing_context

from .context import PROTOCOL_REMINDER
from .model import ModelError
from .token_budget import TOKEN_BUDGET


def token_usage(usage):
    keys = {"prompt_tokens": "input_tokens", "completion_tokens": "output_tokens", "total_tokens": "total_tokens"}
    return {name: usage[key] for key, name in keys.items() if usage and type(usage.get(key)) is int}


def stop_tokens(emit, state, budget, reason):
    emit(state, "token_budget_stopped", token_budget=budget, reason=reason, stop_reason=TOKEN_BUDGET)
    return {"status": "blocked", "stop_reason": TOKEN_BUDGET, "result": reason}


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
                                   "This model has no verified per-request token bound")
            reservation, token_account = runtime.token_budget.reserve(state, attempt, amount)
            if reservation is None:
                return stop_tokens(emit, state, token_account, "Cannot reserve another model attempt safely")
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
                reply = model.complete(messages, definitions, publish)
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
            return stop_tokens(emit, state, token_account, "Provider usage exceeded its declared request bound")
        updates = [message]
        if not message.get("tool_calls"):
            updates.append({"role": "user", "content": PROTOCOL_REMINDER})
        return {"messages": updates, "steps": state["steps"] + 1}
