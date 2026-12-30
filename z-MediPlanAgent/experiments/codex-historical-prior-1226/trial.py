"""Frozen inputs and historical control metadata used by independent audits."""
import hashlib
import json
from candidate import HERE

STEPS = 20
SEED = 17
FREE = HERE.parent/"codex-free-design-1226/frozen.json"
PIN = "6ec1f421f9740f6346ec0437c4033853df4d61c272c1b8220a0db6226c9708e1"
CONTROL = dict(seed=SEED, max_steps=STEPS, access_model="none", solver="off", solver_budget=0,
               endpoint=None, paid_requests=0, tracing=False, controller="offline-script/1")


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "http.client.connect", "urllib.Request"}:
        raise PermissionError("external access disabled")


def check(ok, details):
    if not ok:
        raise AssertionError(str(details)[:1500])


def task(n):
    if n == 16:
        from tools.commission_contract import compile_project
        raw = FREE.read_bytes()
        check(hashlib.sha256(raw).hexdigest() == PIN, "Frozen local brief changed")
        frozen = json.loads(raw)
        c = compile_project(frozen["project"])
        check(c == frozen["contract"], "Contract compilation changed")
        return frozen["project"], c, frozen["organization"]
    from briefs import get_task
    return get_task(n)
