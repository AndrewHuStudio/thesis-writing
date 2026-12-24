"""Isolate the outbound match offline. No CLI start, restore, resume or model call."""

import ast, sys, json, os, re, sqlite3
from pathlib import Path
from contextlib import contextmanager, closing
from unittest.mock import patch
from hashlib import sha256

W = Path("workspace/acceptance/13-1224")
c = W / "cold"


def deny(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "http.client.connect", "urllib.Request"):
        raise PermissionError("offline")


if __name__ == "__main__":
    sys.addaudithook(deny)
    os.environ.update(
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        MEDIPLAN_SCALE_RUN="denied",
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
        MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
        MEDIPLAN_ACCESS_MODEL="Frequency",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
    )
from checkpoint_storage import PackedCheckpoints
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from core import runtime
from core.model import ApiyiModel, encode
from core.store import Store
from agents.brief_design import runtime as assemble
from agents.scale_design import safe_payload
from mediplan import load_prompt, ROLE_STEP_BUDGETS


class Reader(Store):
    def __init__(self, db):
        self.url = db.resolve().as_uri() + "?mode=ro&immutable=1"

    def backfill_dependencies(self, validators):
        # Closed project already has its dependencies. Do not mutate.
        return None

    @contextmanager
    def connection(self, *, write=False):
        if write:
            raise PermissionError("read only")
        with closing(sqlite3.connect(self.url, uri=True)) as db:
            yield db


class Captured(Exception):
    pass


def trace():
    store = Reader(c / "project.sqlite3")
    b = store.read(["design_brief"])["design_brief"][1]
    codec = PackedCheckpoints(JsonPlusSerializer())
    with store.connection() as cx:
        snap = [
            codec.loads_typed((a, v))["channel_values"]
            for a, v in cx.execute(
                "select type,checkpoint from checkpoints where checkpoint_ns like 'specialist_analyst:%' order by checkpoint_id"
            )
        ]
    state = snap[-2]
    assert state["agent"] == "analyst" and state["steps"] == 2 and state["status"] == "running"
    args = [
        json.loads(a["function"]["arguments"])
        for m in state["messages"]
        if m["role"] == "assistant"
        for a in m["tool_calls"]
        if a["function"]["name"] == "program_ground_floor"
    ]
    receipts = [json.loads(m["content"]) for m in state["messages"] if m["role"] == "tool"]
    assert (
        len(args) == len(receipts) == 2 and receipts[0]["error"]["code"] == "schedule" and receipts[1]["ok"]
    )
    assert (
        args[1]["rows"] == args[0]["rows"]
        and "检验" in args[0]["journeys"][0]
        and "检验" not in args[1]["journeys"][0]
    )
    report = dict(
        changed=[k for k in args[0] if args[0][k] != args[1][k]],
        before=args[0]["journeys"][0],
        after=args[1]["journeys"][0],
        row_count=len(args[1]["rows"]),
        rooms=len(b["problem"]["rooms"]),
    )
    code = Path("experiments/campus/live13.py").read_text("utf8")
    pattern = next(
        x.value
        for x in ast.walk(ast.parse(code))
        if isinstance(x, ast.Constant) and type(x.value) is str and x.value.startswith("(?i)https")
    )
    source = b["proposed"]["source"]
    assert re.fullmatch("[a-f0-9]{64}", source)
    assert (
        source
        == sha256(
            json.dumps(
                store.read(["project"])["project"][1],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
    )
    m = ApiyiModel(
        "deepseek-v4.1-flash-1214/bd3", "disabled", base_url="https://tokease.cn/v1", custom_config=True
    )
    rt = assemble(
        m, store, load_prompt, structure11=True, contacts11b="rank", agent_step_budgets=ROLE_STEP_BUDGETS
    )
    agent = rt.agents["analyst"]

    def check(*a, **kw):
        messages, defs, metrics = original(*a, **kw)
        safe_payload(messages, defs)
        payload = encode(m.request_body(messages, defs))
        hits = list(re.finditer(pattern, payload))
        scrub = payload.replace(source, "a" * 64)
        report.update(
            matches=len(hits),
            source_seen=payload.count(source),
            match_in_digest=all(
                v.group().isdigit() and len(v.group()) == 11 and v.group() in source for v in hits
            ),
            only_change_hash_matches=len(re.findall(pattern, scrub)),
            control_phone_rejected=bool(re.search(pattern, "示例 " + ("1" + "3" + "0" * 9))),
            body_bytes=len(payload.encode()),
        )
        raise Captured()

    original = runtime.prepare_turn
    with patch.object(runtime, "prepare_turn", check), patch.object(
        rt.task_budget, "inspect", return_value={"limit": 68, "used": 3, "remaining": 65}
    ):
        try:
            rt.choose(state, agent, rt.scoped_tools(state, rt.registry(agent, False)))
        except Captured:
            pass
    assert report["matches"] and report["match_in_digest"] and report["only_change_hash_matches"] == 0
    return report


if __name__ == "__main__":
    report = trace()
    print(report)
    with (c / "diagnostic.json").open("x", encoding="utf8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
