"""Explicit one-run campus S policy. Never loads configuration or credentials."""
from copy import deepcopy
from threading import local
import os

from langsmith.utils import tracing_is_enabled
from agents.group_design import progress
from agents.scale_design import target
from core.context import CONTEXT_LIMIT
from core.model import ApiyiModel, ModelError, encode, CHAT_COMPLETIONS_PATH
from experiments.campus.schedule import request
from experiments.autonomy_small import closure
from tools.access_policy import require_ready
from tools.campus import expand
from layout_engine.validation import fingerprint
from tools.group_brief import PROJECT, BRIEF, FLOOR, current
from tools.group_design import handoff
from .guard import BASE, ENDPOINT, NAME, Ledger, require
from .exchange import Exchange

S_INPUT = "220a43b60a9aaf06646bf73dee7d6c1e77c105c2b43cd2594bac140125fbb6f7"


def route(native):
    require(type(native) is ApiyiModel and native.custom_config and native.name == NAME
            and native.base_url == BASE and native.base_url + CHAT_COMPLETIONS_PATH == ENDPOINT
            and target(native) == "tokease.cn", "unapproved_route")
    require(type(native.max_output_tokens) is int and 0 < native.max_output_tokens <= 9000,
            "invalid_output_limit")
    require(not tracing_is_enabled() and all(os.getenv(k, "").lower() in ("", "false", "0")
            for k in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING")), "tracing_enabled")
    require(os.getenv("MEDIPLAN_BUILDING_EXPERIMENT", "") in ("", "design"), "wrong_registry")


class CampusRun:
    """One instance, one pair of fresh databases. No implicit authorization or resume."""
    def __init__(self, native, *, authorized=False):
        require(authorized is True, "approval_required")
        route(native)
        self.native = native
        self.ledger = Ledger()
        self.meter = []
        self.expected = request("S")
        require(fingerprint(self.expected) == S_INPUT, "unreviewed_commission")
        self._frozen = S_INPUT
        self.next_stage = "size"
        self.active = None

    def model(self, name, store):
        with self.ledger.lock:
            try:
                require(not self.ledger.stopped and self.next_stage == name and name in ("size", "design")
                        and self.active is None, "stage_order")
                with store.connection() as db:
                    require(db.execute("SELECT key, revision FROM project_state").fetchall()
                            == [(PROJECT, 1)] and not db.execute("SELECT 1 FROM state_writes").fetchone(),
                            "not_fresh")
                require(fingerprint(self.expected) == self._frozen
                        and encode(store.read([PROJECT])[PROJECT]) == encode((1, self.expected)),
                        "different_commission")
                self.active = CampusModel(self, name, store)
                return self.active
            except Exception:
                self.ledger.stopped = "stage_rejected"
                raise

    def finish(self, name, snapshot):
        with self.ledger.lock:
            try:
                model = self.active
                require(model is not None and model.stage == name, "stage_order")
                state, store = snapshot.values, model.store
                require(state["task_id"] == model.exchange.root and state["work_id"] == model.exchange.work,
                        "different_task")
                if name == "design" and self.ledger.stopped == "floor_published":
                    # A local handoff is not an agent's completed finish call.
                    return handoff(store)
                if self.ledger.stopped:
                    raise ValueError(f"{name} stopped: {self.ledger.stopped}")
                require(state["status"] == "completed" and not snapshot.next
                        and progress(store, state)["ready"], "incomplete")
                if name == "size":
                    closure.verify(state, store)
                    ref = state["completion_result"]["artifact"]
                    require(ref["key"] == BRIEF, "wrong_artifact")
                    brief = current(store.read, BRIEF, ref["revision"])
                    require_ready(brief["prediction"])
                    p = brief["problem"]
                    require(p == expand(self.expected, p["brief"]) and len(p["rooms"]) == 28
                            and brief["sources"] == {PROJECT: 1},
                            "changed_schedule")
                    self.expected, self.next_stage = deepcopy(p), "design"
                    self._frozen = fingerprint(p)
                    self.active = None
                else:
                    result = handoff(store)
                    self.ledger.stopped = "verified_floor"
                    return result
            except Exception:
                self.ledger.stopped = self.ledger.stopped or "incomplete"
                raise


class CampusModel:
    name = NAME
    provider = "tokease"
    token_reservation = None

    def __init__(self, run, stage, store):
        self.run, self.stage, self.store = run, stage, store
        self.exchange = Exchange(stage, store, run.expected)
        self.turn = local()
        self.audit = {}

    def history_budget(self, state, maximum):
        # Core provides the live pre-projection state. Reject any loss during projection.
        self.turn.state = deepcopy(state)
        return CONTEXT_LIMIT

    def request_body(self, messages, tools):
        return self.run.native.request_body(messages, tools)

    def complete(self, messages, tools, publish):
        book = self.run.ledger
        with book.lock:
            require(not book.stopped, "run_stopped")
            try:
                require(self.run.active is self, "inactive_stage")
                if self.store.read([FLOOR])[FLOOR][0]:
                    handoff(self.store)
                    book.stopped = "floor_published"
                    raise ModelError("floor_published")
                require(book.attempts < 20, "request_limit")
                native = self.run.native
                route(native)
                state = self.turn.state
                del self.turn.state
                clean, definitions = self.exchange.check(state, messages, tools)
                body = self.request_body(clean, definitions)
                raw = encode(body).encode()
                require(len(raw) <= CONTEXT_LIMIT, "complete_context_too_large")
                require(native.key and native.key.encode() not in raw, "credential_scope")
                book.attempts += 1
                row = dict(attempt=book.attempts, stage=self.stage, role=state["agent"],
                           bytes=len(raw), usage=None)
                self.run.meter.append(row)
                self.audit = row
                # The native implementation uses NoRedirect and one HTTP request only.
                try:
                    answer = native.complete(clean, definitions, publish)
                except Exception:
                    # No provider text in failure logs. Missing usage cannot be safely retried.
                    raise ModelError("transport_failed", retryable=False) from None
                usage = answer.get("usage")
                require(isinstance(usage, dict), "missing_usage")
                i, o, total = (usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
                require(all(type(n) is int and n > 0 for n in (i, o, total)) and i + o == total,
                        "invalid_usage")
                row["usage"] = dict(input=i, output=o, total=total)
                book.charged += total
                require(o <= native.max_output_tokens, "output_overrun")
                self.exchange.record(state, answer, definitions)
                return answer
            except Exception as exc:
                reason = str(exc) if isinstance(exc, ModelError) and not exc.retryable else "transport_or_scope"
                book.stopped = book.stopped or reason
                raise ModelError(reason, retryable=False) from None
