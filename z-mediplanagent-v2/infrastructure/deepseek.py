"""One DS1 request per graph turn. Persist a receipt before releasing the answer."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from time import monotonic

import httpx
from langchain_core.messages import AIMessage

from .data import Denied, decode, encode, fingerprint, require


MODEL = "deepseek-v4.1-flash-1214/ds1"
BASE = "https://tokease.cn/v1"
ENDPOINT = BASE + "/chat/completions"
SETTINGS = Path(__file__).resolve().parents[2] / ".env"
MAX_BYTES = 1_000_000
READ_TIMEOUT = 420

# Only these project-owned labels may appear in clear text in a request manifest.
_FIELDS = frozenset((
    "知识索引", "专业决定", "依据失效", "通行诊断", "委托", "本轮任务", "未决问题", "必要通行条件", "委托行程序列", "有效版本", "已失效需重做",
    "纠错", "已检索", "委托核算", "本地证据", "固定房表要求", "场地", "brief", "topology",
    "prediction", "review", "当前候选", "近期操作", "任务来源", "团队进展", "工作记忆",
    "布局反馈", "待复核", "近期交接", "协作提示", "本版接面变化", "本版复核",
))
_TOOLS = frozenset((
    "find_evidence", "read_evidence", "record_decision",
    "check_program", "search_knowledge", "publish_brief", "prediction_dictionary",
    "predict_access", "lookup_access", "publish_topology", "solve", "inspect_plan", "pause", "transfer", "finish",
))


def request_body(messages: list[dict], tools: list[dict]) -> dict:
    """Build the same payload for local replay and live transport."""
    body = dict(model=MODEL, messages=messages, stream=False)
    if tools:
        body.update(tools=tools, parallel_tool_calls=False)
    return body


def request_manifest(body: dict) -> dict:
    """Hash message slices in wire order. Never persist their contents or arbitrary labels."""
    messages = body["messages"]
    tools = body.get("tools", [])
    start = 1 if messages and messages[0].get("role") == "system" else 0
    context = messages[start:start + 1]
    try:
        visible = decode(context[0].get("content")) if context else {}
    except Denied:
        visible = {}  # Plain-text requests do not have named project fields.
    names = [tool["function"].get("name") for tool in tools if isinstance(tool.get("function"), dict)]
    return dict(schema=1, model=MODEL if body.get("model") == MODEL else None,
                fields=sorted(_FIELDS.intersection(visible)) if isinstance(visible, dict) else [],
                tools=[name for name in names if isinstance(name, str) and name in _TOOLS],
                bytes=len(encode(body)), receipts=sum(m.get("role") == "tool" for m in messages),
                hashes=dict(system=fingerprint(messages[:start]), context=fingerprint(context),
                            history=fingerprint(messages[start + 1:]), tools=fingerprint(tools)))


def _credential():
    """Use the existing host's three literal fields. Ignore proxy and tracing settings."""
    try:
        require(SETTINGS.is_file() and SETTINGS.resolve() == SETTINGS
                and SETTINGS.stat().st_nlink == 1 and SETTINGS.stat().st_size <= 65536,
                "invalid_settings")
        lines = SETTINGS.read_text("utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        raise Denied("invalid_settings") from None
    fields = {}
    for line in lines:
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key not in {"BaseURL", "AGENT_MODEL", "API_KEY"}:
            continue
        require(key not in fields, "duplicate_setting")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        fields[key] = value
    require(fields.get("BaseURL") in (BASE, BASE + "/") and fields.get("AGENT_MODEL") == MODEL,
            "wrong_service")
    token = fields.get("API_KEY", "")
    require(token and token.isascii() and token.isprintable() and " " not in token,
            "invalid_credentials")
    return token


def _usage(tokens):
    if not tokens:
        return None
    require(isinstance(tokens, dict), "invalid_usage")
    usage = dict(input_tokens=tokens.get("prompt_tokens"), output_tokens=tokens.get("completion_tokens"),
                 total_tokens=tokens.get("total_tokens"))
    require(all(type(n) is int and n >= 0 for n in usage.values()), "invalid_usage")
    return usage


class _Incomplete(Denied):
    def __init__(self, reason, tokens):
        super().__init__("incomplete_response")
        allowed = ("length", "content_filter", "stop", "tool_calls")
        try:
            usage = _usage(tokens)
        except Denied:
            usage = None
        self.receipt = dict(finish_reason=reason if reason in allowed else "other", usage_metadata=usage)


def _answer(response):
    """Keep the public answer, calls and reported usage only. Discard private reasoning."""
    try:
        choice = response["choices"][0]
        message = choice["message"]
        require(message["role"] == "assistant", "invalid_response")
        if choice["finish_reason"] != ("tool_calls" if message.get("tool_calls") else "stop"):
            raise _Incomplete(choice["finish_reason"], response.get("usage"))
        calls = []
        for call in message.get("tool_calls") or []:
            function = call["function"]
            args = decode(function["arguments"])
            require(call["type"] == "function" and isinstance(args, dict)
                    and call["id"] and function["name"], "invalid_tool_call")
            calls.append(dict(name=function["name"], args=args, id=call["id"], type="tool_call"))
        content = message.get("content") or ""
        require(isinstance(content, str) and (calls or content.strip()), "invalid_response")
        return AIMessage(content=content, tool_calls=calls, usage_metadata=_usage(response.get("usage")))
    except (IndexError, KeyError, TypeError, ValueError, AttributeError):
        raise Denied("invalid_response") from None


def _send(raw, token):
    timeout = httpx.Timeout(read=READ_TIMEOUT, connect=15, write=30, pool=180)
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout) as client:
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        with client.stream("POST", ENDPOINT, headers=headers, content=raw) as response:
            require(response.status_code == 200, f"provider_http_{response.status_code}")
            require(response.headers.get("content-type", "").split(";")[0].strip() == "application/json",
                    "invalid_content_type")
            data = bytearray()
            deadline = monotonic() + READ_TIMEOUT
            for block in response.iter_bytes():
                require(monotonic() < deadline, "response_timeout")
                require(len(data) + len(block) <= MAX_BYTES, "response_too_large")
                data.extend(block)
    return _answer(decode(data))


class DeepSeek:
    """Store request digests, a redacted manifest and the recoverable parsed answer locally."""

    def __init__(self, db_path: Path):
        self.path = Path(db_path)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            require(not self.path.is_symlink() and (not self.path.exists() or
                    (self.path.is_file() and self.path.stat().st_nlink == 1)), "unsafe_journal")
            self.path.touch(mode=0o600, exist_ok=True)
        except OSError:
            raise Denied("journal_error") from None
        with self._db() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS ds1_requests (
                    thread_id TEXT, turn INTEGER, role TEXT, digest TEXT, status TEXT,
                    answer BLOB, elapsed_ms INTEGER DEFAULT 0, started_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (thread_id, turn)
                )
            """)

    @contextmanager
    def _db(self):
        try:
            with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
                db.row_factory = sqlite3.Row
                yield db
        except sqlite3.Error:
            raise Denied("journal_error") from None

    def invoke(self, *, thread_id: str, turn: int, role: str,
               messages: list[dict], tools: list[dict]) -> AIMessage:
        body = request_body(messages, tools)
        raw = encode(body)
        require(len(raw) <= MAX_BYTES, "request_too_large")
        key = (thread_id, turn)
        digest = fingerprint([role, body])
        # Committed before transport. Even a process kill leaves a durable no-resend marker.
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM ds1_requests WHERE thread_id=? AND turn=?", key).fetchone()
            if prior:
                require(prior["digest"] == digest, "turn_conflict")
                require(prior["status"] == "ok", prior["status"])
                return AIMessage.model_validate(decode(prior["answer"]))
            require(not db.execute("SELECT 1 FROM ds1_requests WHERE thread_id=? AND status='delivery_unknown'",
                                   (thread_id,)).fetchone(), "delivery_unknown")
            token = _credential()
            db.execute("INSERT INTO ds1_requests(thread_id,turn,role,digest,status) VALUES (?,?,?,?,'delivery_unknown')",
                       (*key, role, digest))
            # Migrate only on a fresh send. Existing receipts cannot attest to a reconstructed manifest.
            db.execute("""CREATE TABLE IF NOT EXISTS request_parts (
                thread_id TEXT, turn INTEGER, manifest BLOB, PRIMARY KEY (thread_id, turn)
            )""")
            db.execute("INSERT INTO request_parts(thread_id,turn,manifest) VALUES (?,?,?)",
                       (*key, encode(request_manifest(body))))
        start = monotonic()
        status, answer = "delivery_unknown", None
        try:
            result = _send(raw, token)
            answer = encode(result.model_dump(mode="json"))
            status = "ok"
            return result
        except Denied as exc:
            status = str(exc)
            if isinstance(exc, _Incomplete):
                answer = encode(exc.receipt)
            raise
        except (httpx.HTTPError, OSError):
            raise Denied("delivery_unknown") from None
        finally:
            with self._db() as db:
                db.execute("UPDATE ds1_requests SET status=?,answer=?,elapsed_ms=? WHERE thread_id=? AND turn=?",
                           (status, answer, round((monotonic() - start) * 1000), *key))

    def usage(self, thread_id: str) -> dict:
        counts = dict(model=MODEL, requests=0, succeeded=0, failed=0, unknown=0, by_role={},
                      input_tokens=0, output_tokens=0, total_tokens=0, unreported=0, elapsed_ms=0)
        with self._db() as db:
            for row in db.execute("SELECT * FROM ds1_requests WHERE thread_id=?", (thread_id,)):
                role = row["role"]
                counts["requests"] += 1
                counts["elapsed_ms"] += row["elapsed_ms"]
                counts["by_role"][role] = counts["by_role"].get(role, 0) + 1
                counts[{"ok": "succeeded", "delivery_unknown": "unknown"}.get(row["status"], "failed")] += 1
                usage = decode(row["answer"])["usage_metadata"] if row["answer"] else None
                if usage:
                    for key in ("input_tokens", "output_tokens", "total_tokens"):
                        counts[key] += usage[key]
                else:
                    counts["unreported"] += 1
        return counts
