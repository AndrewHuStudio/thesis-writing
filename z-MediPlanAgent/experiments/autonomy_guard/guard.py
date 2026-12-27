"""Fail-closed campus S request inspection. No live transport or credential access."""
from hashlib import sha256
import json
from threading import Lock

from langsmith.utils import tracing_is_enabled
from agents.scale_design import MODEL, safe_payload
from core.model import ApiyiModel, CHAT_COMPLETIONS_PATH, ModelError, encode
from tools.group_brief import BRIEF, FLOOR, PROGRAM, PROJECT

BASE = "https://tokease.cn/v1"
ENDPOINT = "https://tokease.cn/v1/chat/completions"
NAME = "deepseek-v4.1-flash-1214/bd3"
MARKER = "\n\nCurrent task completion standard: "
# Only reviewed, minimized requests may reach the budget gate. Never learn pins at runtime.
PINS = {
    "size": "0a36ecad78e6d23b0a70d69bc275eed52325a3d533dac770ef85687f51ee3e92",
    "design": "ea38ffbf0b7f52e841140c627dd5ffbd6daa799f726c4c065ace4664178384fc",
}


def require(ok, code):
    if not ok:
        raise ModelError(code, retryable=False)


class Ledger:
    """One in-process ledger per run. Serialize checks, attempts and settlement."""
    def __init__(self):
        self.lock = Lock()
        self.attempts = self.charged = 0
        self.stopped = None

    def stop(self, reason="verified_floor"):
        with self.lock:
            self.stopped = self.stopped or reason

    def _attempt(self, bounds, once):
        with self.lock:
            require(not self.stopped, "run_stopped")
            try:
                require(self.attempts < 20, "request_limit")
                require(bounds is not None, "unverified_token_bounds")
                prompt, completion = bounds
                require(all(type(n) is int and n > 0 for n in bounds), "invalid_bounds")
                reserve = prompt + completion
                require(self.charged + reserve <= 120000, "token_limit")
                self.charged += reserve
                self.attempts += 1
                answer = once()
                usage = answer.get("usage")
                require(isinstance(usage, dict), "missing_usage")
                i, o, n = (usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
                require(all(type(v) is int and v > 0 for v in (i, o, n)) and
                        i + o == n and i <= prompt and o <= completion, "invalid_usage")
                self.charged -= reserve - n
                return answer
            except BaseException as exc:
                self.stopped = "attempt_failed"
                if isinstance(exc, ModelError) and not exc.retryable:
                    raise
                raise ModelError("transport_failed", retryable=False) from None


def minimize(messages):
    require([m.get("role") for m in messages] == ["system", "user"], "unreviewed_history")
    prefix, sep, raw = messages[0]["content"].partition(MARKER)
    require(sep and raw, "missing_contract")
    contract = json.loads(raw)
    work = contract["project_work"]
    removed = []
    if "budget" in contract:
        del contract["budget"]
        removed.append("budget")
    if "annotation" in work:
        del work["annotation"]
        removed.append("project_work.annotation")
    copy = [dict(messages[0], content=prefix + sep + encode(contract)), messages[1].copy()]
    return copy, removed, sorted(work)


def publication_reference(store, turn, assistant, tool):
    """Offline audit only. turn must come from the active isolated task, never a message.

    Verify the first sizing publication and extract a fixed reference. The surrounding
    conversation, source arguments and receipt text remain unapproved by Guard.
    """
    from core.runtime import Runtime
    from experiments.campus.schedule import request
    from tools.campus import expand

    try:
        require(assistant["role"] == "assistant" and tool["role"] == "tool", "wrong_roles")
        call, = assistant["tool_calls"]
        require(call["type"] == "function" and call["function"]["name"] == PROGRAM.name,
                "wrong_tool")
        args = json.loads(call["function"]["arguments"])
        receipt = json.loads(tool["content"])
        ref = {"key": BRIEF, "revision": 1}
        require(receipt["ok"] is True and receipt["tool"] == PROGRAM.name
                and receipt["call_id"] == tool["tool_call_id"] == call["id"]
                and encode(receipt["data"]) == encode(ref), "invalid_reference")
        operation = Runtime.operation_id(turn, call)
        with store.connection() as db:
            row = db.execute("SELECT request, revision FROM state_writes WHERE operation_id=?",
                             (operation,)).fetchone()
            require(row == (encode(["publication", BRIEF, 0, [PROGRAM.name, args]]), 1),
                    "unverified_publication")
            versions = store.read_values(db, [PROJECT, BRIEF])
            require(versions[PROJECT] == (1, request("S")), "wrong_commission")
            revision, brief = versions[BRIEF]
            require(revision == 1 and brief["sources"] == {PROJECT: 1}
                    and brief["problem"] == expand(versions[PROJECT][1], args), "changed_brief")
        return ref
    except Exception:
        raise ModelError("unverified_publication", retryable=False) from None


class Guard:
    """Pass to mediplan() instead of a credentialed model. There is no send path."""
    provider = "tokease"
    name = NAME
    token_reservation = None

    def __init__(self, ledger, stage, store, *, base_url=BASE, model_name=NAME, max_output_tokens=9000):
        self.ledger, self.stage, self.store, self.audit = ledger, stage, store, {}
        try:
            require(not tracing_is_enabled(), "tracing_enabled")
            require(stage in PINS and base_url == BASE and base_url + CHAT_COMPLETIONS_PATH == ENDPOINT
                    and model_name == MODEL == NAME, "unapproved_route")
            require(type(max_output_tokens) is int and 0 < max_output_tokens <= 9000, "output_limit")
            self._shape = ApiyiModel(NAME, "", base_url=BASE, custom_config=True,
                                     max_output_tokens=max_output_tokens)
        except Exception:
            ledger.stop("configuration")
            raise

    def request_body(self, messages, tools):
        return self._shape.request_body(messages, tools)

    def complete(self, messages, tools, publish):
        try:
            require(not self.ledger.stopped, "run_stopped")
            require(not tracing_is_enabled(), "tracing_enabled")
            # Stop conservatively on publication. Verification stays with the local handoff.
            require(not self.store.read([FLOOR])[FLOOR][0], "floor_published")
            clean, removed, fields = minimize(messages)
            safe_payload(clean, tools)
            body = self.request_body(clean, tools)
            raw = encode(body).encode()
            digest = sha256(raw).hexdigest()
            self.audit = dict(removed=removed, minimized_bytes=len(raw), sha256=digest)
            require(digest == PINS[self.stage], "unreviewed_payload")
            self.audit.update(fields=fields, tools=[t["function"]["name"] for t in tools])
            # Neither the local max_input_tokens declaration nor UTF-8 length proves a bound.
            return self.ledger._attempt(None, None)
        except ModelError:
            self.ledger.stop("strict_stop")
            raise
        except Exception:
            self.ledger.stop("scope")
            raise ModelError("unapproved_scope", retryable=False) from None
