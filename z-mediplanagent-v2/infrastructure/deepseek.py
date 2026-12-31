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


def _answer(response):
    """Keep the public answer, calls and reported usage only. Discard private reasoning."""
    try:
        choice = response["choices"][0]
        message = choice["message"]
        require(message["role"] == "assistant", "invalid_response")
        calls = []
        for call in message.get("tool_calls") or []:
            function = call["function"]
            args = decode(function["arguments"])
            require(call["type"] == "function" and isinstance(args, dict)
                    and call["id"] and function["name"], "invalid_tool_call")
            calls.append(dict(name=function["name"], args=args, id=call["id"], type="tool_call"))
        require(choice["finish_reason"] == ("tool_calls" if calls else "stop"), "incomplete_response")
        content = message.get("content") or ""
        require(isinstance(content, str) and (calls or content.strip()), "invalid_response")
        tokens = response.get("usage")
        usage = None
        if tokens:
            usage = dict(input_tokens=tokens["prompt_tokens"], output_tokens=tokens["completion_tokens"],
                         total_tokens=tokens["total_tokens"])
            require(all(type(n) is int and n >= 0 for n in usage.values()), "invalid_usage")
        return AIMessage(content=content, tool_calls=calls, usage_metadata=usage)
    except (IndexError, KeyError, TypeError, ValueError, AttributeError):
        raise Denied("invalid_response") from None


def _send(raw, token):
    timeout = httpx.Timeout(180, connect=15, write=30)
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout) as client:
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        with client.stream("POST", ENDPOINT, headers=headers, content=raw) as response:
            require(response.status_code == 200, f"provider_http_{response.status_code}")
            require(response.headers.get("content-type", "").split(";")[0].strip() == "application/json",
                    "invalid_content_type")
            data = bytearray()
            deadline = monotonic() + 180
            for block in response.iter_bytes():
                require(monotonic() < deadline, "response_timeout")
                require(len(data) + len(block) <= MAX_BYTES, "response_too_large")
                data.extend(block)
    return _answer(decode(data))


class DeepSeek:
    """Store only the request digest and a recoverable, parsed answer in the local job DB."""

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
        body = dict(model=MODEL, messages=messages, stream=False)
        if tools:
            body.update(tools=tools, parallel_tool_calls=False)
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
        start = monotonic()
        status, answer = "delivery_unknown", None
        try:
            result = _send(raw, token)
            answer = encode(result.model_dump(mode="json"))
            status = "ok"
            return result
        except Denied as exc:
            status = str(exc)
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
