"""One anonymous paid run only. Read the fixed brief, leave the real runtime in control."""

from pathlib import Path
import os, sys, ssl, http.client, json, datetime, threading, sqlite3, re
from contextlib import closing, redirect_stdout, redirect_stderr
from hashlib import sha256

W = Path(__file__).resolve().parents[2] / "workspace/acceptance/13-1224"
R = W / "cold"
DB = R / "project.sqlite3"
MODEL = "deepseek-v4.1-flash-1214/bd3"
ENDPOINT = "https://tokease.cn/v1"
CAP = 10_000_000_000
GOAL = (
    "匿名300床中型综合医院门诊层，按现有委托独立设计并交付。由 Analyst 分析场地与需求，提出房表、容量和假设，模拟策划自动采用。"
    "请委派 Topology 比较组织类型并结合真实 Frequency 作有理由的取舍，独立发布建筑、组团与科内图谱。"
    "本次接口为结构化发布，concept.structure.scoring 必须为 true，仍可拒绝不合理连接。"
    "Layout 用工具试排并说明形体和使用。只在实际反馈确有必要时按回执修订组织一次，再试排一次。"
    "Lead 只选当前合法候选并交付，说明设计局限。不要人为设置冲突或索取第二案。每次仅调用一个工具。"
)
os.environ.update(
    MEDIPLAN_BUILDING_EXPERIMENT="brief09",
    MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
    MEDIPLAN_ACCESS_MODEL="Frequency",
    MEDIPLAN_ROOM_TARGETS="programme-area/1",
    LANGCHAIN_TRACING_V2="false",
    LANGSMITH_TRACING="false",
    MEDIPLAN_SCALE_RUN="authorized",
)
permit = threading.local()


def protect(event, args):
    if event in (
        "socket.connect",
        "socket.getaddrinfo",
        "http.client.connect",
        "urllib.Request",
    ) and not getattr(permit, "active", False):
        raise PermissionError("external connection disabled")
    if event == "sqlite3.connect" and "13-1224" not in str(args[0]) and str(args[0]) != ":memory:":
        raise PermissionError("external database disabled")
    if (
        event == "open"
        and isinstance(args[0], str)
        and set(Path(args[0]).parts) & {"09-1224", "10-1224", "10B-1224", "11-1224", "11B-1224", "12-1224"}
    ):
        raise PermissionError("prior data disabled")


if __name__ == "__main__":
    sys.addaudithook(protect)
import mediplan
from core.model import ApiyiModel, ModelError, streamed_message, verified_message, encode
from core.context import CONTEXT_LIMIT
from agents.scale_design import safe_payload, target


def now():
    return str(datetime.datetime.now())


def log(msg):
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(now() + " " + msg + "\n\n")


def record(file, **data):
    with (R / file).open("a", encoding="utf8") as f:
        f.write(encode(dict(at=now(), **data)) + "\n")
        f.flush()
        os.fsync(f.fileno())


def require(ok, reason):
    if not ok:
        raise ModelError(reason, retryable=False)


def quote(n, limit):
    return (n + 1024) * 700 + limit * 2800


def account(u):
    require(isinstance(u, dict), "usage_missing")
    i, o, total = (u.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    require(all(type(v) == int and v > 0 for v in (i, o, total)) and total >= i + o, "usage_unknown")
    reasoning = (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
    require(type(reasoning) == int and reasoning >= 0, "reasoning_unknown")
    bill = max(total - i, o, reasoning)
    return dict(input=i, output=o, total=total, reasoning=reasoning), i * 700 + bill * 2800


def validate(m, raw):
    require(
        m.base_url == ENDPOINT and m.name == MODEL and m.custom_config and target(m) == "tokease.cn",
        "route",
    )
    require(len(raw) <= CONTEXT_LIMIT and 1 <= m.max_output_tokens <= 9000, "context_limit")
    require(
        m.key.encode() not in raw
        and not re.search(
            r"(?i)https?://|[a-z]:\\\\|bearer\s|sk-[a-z0-9_-]{9}|[\w.\-]+@[\w.-]+\.\w+|原始图像|身份证号|病历号|(?<!\d)1[3-9]\d{9}(?!\d)|\.py\b|def \w+\(|[市县区省][\u4e00-\u9fa5]{0,8}医院|[\u4e00-\u9fa5]+大学附属|<script|data:image|\.env\b|\.sqlite|用户姓名|真实姓名|annotation\.json|polygon_px|thesis-writing",
            raw.decode(),
        ),
        "scope",
    )


def allow(used, count, cost):
    require(count < 68, "attempt_limit")
    require(used + cost < CAP, "projected_threshold")


def revisions():
    with closing(sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        return dict(c.execute("select key,max(revision) from artifact_revisions group by key"))


def action_check(reply, state):
    calls = reply.get("tool_calls", [])
    require(len(calls) <= 1, "multiple_calls")
    if not calls:
        return "text"
    call = calls[0]["function"]
    name = call["name"]
    brief, org, study, floor = [
        state.get(k, 0) for k in ("design_brief", "ground_organization", "ground_study", "floor_layout")
    ]
    require(
        name
        in (
            "program_ground_floor",
            "organize_ground_floor",
            "study_ground_floor",
            "select_ground_floor",
            "delegate",
            "finish",
            "consult_access",
        ),
        "outside_role",
    )
    if name == "program_ground_floor":
        require(not brief, "repeated_programme")
    if name == "organize_ground_floor":
        require(org < 2 and org == study and not floor, "revision_limit")
    if name == "study_ground_floor":
        require(study < 2 and org == study + 1 and not floor, "study_limit")
    if name == "select_ground_floor":
        require(not floor, "selection_repeat")
    return name


class Meter:
    def __init__(self):
        self.lock = threading.Lock()
        self.used = 0
        self.seen = set()
        self.stopped = False

    def execute(self, m, messages, tools, publish):
        require(self.lock.acquire(False), "concurrent")
        try:
            require(not self.stopped, "previous_stop")
            safe_payload(messages, tools)
            raw = encode(m.request_body(messages, tools)).encode()
            validate(m, raw)
            sig = sha256(raw).hexdigest()
            require(sig not in self.seen, "duplicate_request")
            cost = quote(len(raw), m.max_output_tokens)
            allow(self.used, len(self.seen), cost)
            state = revisions()
            n = len(self.seen) + 1
            record(
                "meter.jsonl",
                stage="reserved",
                model=MODEL,
                n=n,
                bytes=len(raw),
                digest=sig,
                pre_nano=cost,
                prior_nano=self.used,
                versions=state,
            )
            self.seen.add(sig)
            answer = once(m, raw, publish)
            usage, actual = account(answer.get("usage"))
            self.used += actual
            record(
                "meter.jsonl", stage="usage", n=n, usage=usage, estimate_nano=actual, total_nano=self.used
            )
            require(self.used < CAP, "actual_usage_threshold")
            action = action_check(answer, state)
            record("meter.jsonl", stage="action", n=n, action=action)
            log(
                f"真实请求 {n}，回复动作 {action}，输入 {usage['input']}，输出 {usage['output']}，累计预估 {self.used/1e9:.6f} 元。"
            )
            return answer
        except Exception as exc:
            self.stopped = True
            reason = (
                str(exc)
                if isinstance(exc, ModelError) and re.fullmatch("[a-z_0-9]+", str(exc))
                else type(exc).__name__
            )
            record("meter.jsonl", stage="stop", n=len(self.seen), reason=reason, known_nano=self.used)
            log("请求已停止，原因 " + reason + "。缺失的用量不按免费计算。不重试。")
            raise ModelError(reason, retryable=False) from None
        finally:
            self.lock.release()


def once(m, raw, publish):
    conn = http.client.HTTPSConnection("tokease.cn", 443, timeout=120, context=ssl.create_default_context())
    try:
        permit.active = True
        conn.request(
            "POST",
            "/v1/chat/completions",
            body=raw,
            headers={
                "Authorization": "Bearer " + m.key,
                "Content-Type": "application/json",
                "Connection": "close",
            },
        )
        permit.active = False
        res = conn.getresponse()
        require(res.status == 200, "http_" + str(res.status))
        if res.headers.get_content_type() == "application/json":
            payload = json.loads(res.read(1048577))
            ch = payload["choices"][0]
            return verified_message(ch["message"], ch.get("finish_reason")) | {
                "usage": payload.get("usage")
            }
        require(res.headers.get_content_type() == "text/event-stream", "unknown_response")
        return streamed_message(res, publish)
    finally:
        permit.active = False
        conn.close()


meter = Meter()


class Paid(ApiyiModel):
    def complete(self, messages, tools, publish):
        return meter.execute(self, messages, tools, publish)


class Sink:
    def __init__(self):
        self.buf = ""

    def flush(self):
        pass

    def write(self, v):
        self.buf += v
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if not line.startswith("{"):
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("kind") not in (
                "task_started",
                "model_request",
                "model_finished",
                "tool_started",
                "tool_result",
                "completion_checked",
                "delegated",
                "model_failed",
            ):
                continue
            data = {
                k: e[k]
                for k in (
                    "kind",
                    "task_id",
                    "model",
                    "agent",
                    "tool",
                    "specialist",
                    "verified",
                    "attempt",
                    "budget",
                    "call_id",
                )
                if k in e
            }
            if e["kind"] == "tool_result":
                r = e["receipt"]
                detail = r.get("data") or {}
                v = {k: r[k] for k in ("tool", "call_id", "elapsed_ms", "ok") if k in r}
                if isinstance(detail, dict):
                    v["data"] = {k: detail[k] for k in ("key", "revision") if k in detail}
                if not r.get("ok"):
                    v["error"] = {"code": r.get("error", {}).get("code", "unknown")}
                data["receipt"] = v
                log(
                    f"真实工具 {e.get('agent')} / {v.get('tool')}，成功 {v.get('ok')}，{v.get('data',{})}。"
                )
            record("events.jsonl", **data)
        return len(v) if isinstance(v, str) else 0


def check():
    p = Paid.from_agent_config(mediplan.settings())
    require(
        sha256((W / "commission.json").read_bytes()).hexdigest()
        == json.loads((W / "check1/gate.json").read_bytes())["commission_sha256"],
        "wrong_project",
    )
    validate(p, encode(p.request_body([dict(role="user", content=GOAL)], [])).encode())
    require(
        p.max_output_tokens == 9000 and p.request_body([], [])["thinking"] == {"type": "disabled"}, "limits"
    )
    for fn in (
        lambda: allow(CAP - 1, 2, 5),
        lambda: allow(0, 68, 1),
        lambda: account(None),
        lambda: validate(p, b"x" * (CONTEXT_LIMIT + 1)),
        lambda: action_check(
            {"tool_calls": [{"function": {"name": "study_ground_floor"}}]},
            {"ground_study": 2, "ground_organization": 2},
        ),
    ):
        try:
            fn()
        except ModelError as e:
            if e.retryable:
                raise ValueError("retry")
        else:
            raise ValueError("gate")
    require(account(dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))[1] == 126000, "cost")
    require(not R.exists(), "already_started")
    print("offline guards passed", p.name, flush=True)


def run():
    check()
    R.mkdir()
    log(
        "真实验收锁定唯一 cold 目录，CLI seed 后 start，禁重试、并发、重定向、回退，按 UTF-8 字节数加 1024 作输入估算并预留 9000 输出。"
    )
    mediplan.ApiyiModel = Paid
    opts = ["--db", str(DB), "--events"]
    require(mediplan.main(opts + ["seed", str(W / "commission.json")]) == 0, "seed")
    try:
        with (R / "result.json").open("x", encoding="utf8") as out, redirect_stdout(out), redirect_stderr(
            Sink()
        ):
            status = mediplan.main(opts + ["start", GOAL, "--task-steps", "68"])
    finally:
        record("end.json", attempts=len(meter.seen), known_nano=meter.used, versions=revisions())
        log(
            f"唯一冷启动结束，尝试 {len(meter.seen)} 次，已知用量预估 {meter.used/1e9:.6f} 元。版本 {revisions()}。"
        )
    print("exit", status, len(meter.seen), meter.used, revisions())


if __name__ == "__main__":
    if sys.argv[1:] == ["precheck"]:
        check()
    elif sys.argv[1:] == ["single-actual-bd3"]:
        run()
    else:
        raise SystemExit("No action selected")
