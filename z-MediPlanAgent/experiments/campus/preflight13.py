"""Offline fee-bound probe. Never starts a model task or implements a sending path."""

from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch
from threading import Lock
from hashlib import sha256
import json, os, sys

W = Path(__file__).resolve().parents[2] / "workspace/acceptance/13-1224"
NAME = "deepseek-v4.1-flash-1214/bd3"
GOAL = (
    "匿名300床中型综合医院门诊。Analyst 自主提出房间与容量假设，模拟委托采用。"
    "Topology 比较建筑组织并评议 Frequency 候选，独立发布公共图、功能分区及角色接入。"
    "Layout 按发布版试排。确有冲突时最多依据具体反馈修订一次。"
    "Lead 只选择当前通过必要复核的候选，说明建筑和使用限制。"
)
CAP = 10_000_000  # millionths of one yuan
LIMIT = 68


def read(p):
    return json.loads(p.read_bytes())


def save(p, data):
    with p.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


@dataclass(frozen=True)
class Bounds:
    # Rates in millionths of CNY per million tokens, multiplier in ppm.
    input_rate: int
    output_rate: int
    effective_ppm: int | None = None
    all_input_tokens: int | None = None
    all_output_including_reasoning: int | None = None
    failed_or_partial_fee: int | None = None
    minimum_fee: int | None = None
    extra_fees_and_rounding: int | None = None
    one_bill_per_attempt: bool = False

    def missing(self):
        return [k for k, v in vars(self).items() if v is None or v is False]

    def worst(self):
        if self.missing():
            raise ValueError("unverified_charge")
        if self.one_bill_per_attempt is not True:
            raise ValueError("unverified_transport")
        for k, v in vars(self).items():
            if k != "one_bill_per_attempt" and (
                type(v) != int or v < 0 or (not v and not k.endswith(("fee", "rounding")))
            ):
                raise ValueError("bad_bound")
        base = (
            self.input_rate * self.all_input_tokens + self.output_rate * self.all_output_including_reasoning
        )
        scaled = (base * self.effective_ppm + 10**12 - 1) // 10**12
        return max(self.minimum_fee, scaled, self.failed_or_partial_fee) + self.extra_fees_and_rounding


class Simulation:
    """One local simulation only. No refunds after failure, no actual transport."""

    def __init__(self):
        self.held = 0
        self.attempts = 0
        self.lock = Lock()
        self.stopped = False
        self.feedback = 0

    def reserve(self, bounds, step, *, attempt=1, model=NAME, revision=False):
        if not self.lock.acquire(False):
            raise ValueError("concurrent")
        try:
            if self.stopped:
                raise ValueError("stopped")
            if model != NAME:
                raise ValueError("route")
            if attempt != 1 or step != self.attempts + 1:
                raise ValueError("retry_or_replay")
            if step > LIMIT:
                raise ValueError("steps")
            if revision and self.feedback:
                raise ValueError("revision")
            charge = bounds.worst()
            if self.held + charge > CAP:
                raise ValueError("fee_limit")
            self.held += charge
            self.attempts += 1
            self.feedback += int(revision)
        except ValueError:
            self.stopped = True
            raise
        finally:
            self.lock.release()


def simulation():
    # Hypothetical values exercise boundary arithmetic only. Never used as evidence.
    b = Bounds(700000, 2800000, 1000000, 192000, 9000, 0, 0, 0, True)
    report = {}

    def reject(key, expected, s, bound, step, **args):
        prior = (s.held, s.attempts)
        try:
            s.reserve(bound, step, **args)
        except ValueError as e:
            assert str(e) == expected and (s.held, s.attempts) == prior
            report[key] = dict(reason=str(e), reserved_micro=s.held, simulated_attempts=s.attempts)
        else:
            raise AssertionError(key)

    for key in vars(b):
        reject(key, "unverified_charge", Simulation(), replace(b, **{key: None}), 1)
    s = Simulation()
    assert b.worst() == 159600
    for n in range(1, 63):
        s.reserve(b, n)
    reject("next", "fee_limit", s, b, 63)
    reject("after_stop", "stopped", s, b, 63)
    reject("route", "route", Simulation(), b, 1, model=NAME.split("/")[0])
    reject("retry", "retry_or_replay", Simulation(), b, 1, attempt=2)
    reject("failure", "fee_limit", Simulation(), replace(b, failed_or_partial_fee=CAP + 1), 1)
    reject("minimum", "fee_limit", Simulation(), replace(b, minimum_fee=CAP + 1), 1)
    reject("extra", "fee_limit", Simulation(), replace(b, minimum_fee=CAP, extra_fees_and_rounding=1), 1)
    s = Simulation()
    s.reserve(replace(b, failed_or_partial_fee=CAP), 1)
    reject("held_on_failure", "fee_limit", s, b, 2)
    s = Simulation()
    with s.lock:
        reject("parallel", "concurrent", s, b, 1)
    s.reserve(b, 1, revision=True)
    reject("second_feedback", "revision", s, b, 2, revision=True)
    s = Simulation()
    low = replace(b, all_input_tokens=1000)
    for n in range(1, 69):
        s.reserve(low, n)
    reject("workflow", "steps", s, low, 69)
    return dict(hypothetical_only=True, assumptions=vars(b), per_attempt_micro=b.worst(), negative=report)


class StopBeforeTurn(Exception):
    pass


def probe(folder):
    from core.model import ApiyiModel, encode
    from core.observability import settings
    from core.task import intake
    from core import runtime
    from agents.scale_design import safe_payload, target, RestrictedTransport
    from agents.brief_design import Night
    from tools.group_brief import ALL
    import mediplan

    config = read(W / "config.json")
    price = read(W / "prices.json")
    assert price["model"] == NAME and price["key_unlimited"] is True
    assert not price["wallet"]["has_cap_evidence"]
    rates = {r["key"]: r["platform"] for r in price["periods"][0]}
    assert rates["input"] <= 0.70 and rates["output"] <= 2.80
    actual = Bounds(700000, 2800000)
    case = W / "commission.json"
    x = read(case)
    assert list(x) == ["project"] and "rooms" not in x["project"]
    assert x["project"]["commission09"]["beds"] == 300
    safe_payload([x], [])
    db = folder / "preflight.sqlite3"
    assert not db.exists()
    assert mediplan.main(["--db", str(db), "seed", str(case)]) == 0
    store = mediplan.Store(db)
    assert mediplan.group_project(store)
    assert [store.read([k])[k][0] for k in ALL] == [1, 0, 0, 0, 0, 0]
    m = ApiyiModel.from_agent_config(settings())
    assert target(m) == "tokease.cn" and m.name == NAME and m.base_url == "https://tokease.cn/v1"
    assert m.max_input_tokens == config["input_limit"] and m.max_output_tokens == config["output_limit"]
    observed = []
    original = Night.graph

    def capture(self, entry, **kw):
        if entry == "lead":
            observed.append(self)
        return original(self, entry, **kw)

    with patch.object(Night, "graph", capture):
        mediplan.mediplan(m, store)
    (rt,) = observed
    assert isinstance(rt.model, RestrictedTransport)
    agent = rt.agents["lead"]
    task = dict(
        goal=GOAL, task_type="ground_delivery", task_scope=dict(operation="design"), task_budget=LIMIT
    )
    state = task | intake(rt, agent, False, task, {})
    tools = rt.scoped_tools(state, rt.registry(agent, True))
    original_prepare = runtime.prepare_turn
    result = {}

    def before(*a, **kw):
        messages, defs, metrics = original_prepare(*a, **kw)
        safe_payload(messages, defs)
        body = rt.model.request_body(messages, defs)
        raw = encode(body)
        assert body["model"] == NAME and body["thinking"] == {"type": "disabled"}
        assert [r["role"] for r in messages] == ["system", "user"]
        assert m.key not in raw and not any(
            k in raw for k in ('"boxes":', '"columns":', '"plan_id":', "polygon_px", "@", "sk-")
        )
        names = sorted(t["function"]["name"] for t in defs)
        assert names == ["delegate", "finish"]
        s = Simulation()
        try:
            s.reserve(actual, 1)
        except ValueError as e:
            assert str(e) == "unverified_charge" and s.held == s.attempts == 0
            result.update(
                status="blocked_before_dispatch",
                attempts=0,
                steps=0,
                held_micro=0,
                missing=actual.missing(),
                reason=str(e),
                model=NAME,
                lead_tools=names,
                roles=[r["role"] for r in messages],
                task_limit=state["task_step_limit"],
                first_bytes=metrics["context_bytes"],
                first_sha256=sha256(raw.encode()).hexdigest(),
                commission_sha256=sha256(case.read_bytes()).hexdigest(),
                runtime=type(rt).__name__,
                token_reservation=m.token_reservation,
            )
            raise StopBeforeTurn from None
        raise AssertionError("missing evidence accepted")

    with patch.object(runtime, "prepare_turn", before), patch.object(
        ApiyiModel, "complete", side_effect=AssertionError("paid path")
    ) as trap:
        try:
            rt.choose(state, agent, tools)
        except StopBeforeTurn:
            pass
        trap.assert_not_called()
    assert result and not (rt.task_budget.inspect(state) or {}).get("used")
    result["versions_after"] = {k: store.read([k])[k][0] for k in ALL}
    assert list(result["versions_after"].values()) == [1, 0, 0, 0, 0, 0]
    return result


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "urllib.Request", "http.client.connect"):
        raise PermissionError("no network")
    if event == "sqlite3.connect" and str(args[0]) != ":memory:" and "13-1224" not in str(args[0]):
        raise PermissionError("preflight database only")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2 or not sys.argv[1].isalnum():
        raise SystemExit("Choose a fresh alphanumeric offline run name")
    sys.addaudithook(offline)
    os.environ.update(
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
        MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
        MEDIPLAN_ACCESS_MODEL="Frequency",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
        MEDIPLAN_SCALE_RUN="denied",
    )
    folder = W / sys.argv[1]
    folder.mkdir()
    save(folder / "simulation.json", simulation())
    report = probe(folder)
    save(folder / "gate.json", report)
    print(report)
