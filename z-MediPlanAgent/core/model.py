"""OpenAI-compatible streaming transport for agent model calls."""

import json
import math
import os
from dataclasses import dataclass, field
from http.client import HTTPException
from typing import Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


APIYI_BASE_URL = "https://api.apiyi.com/v1"
AGENT_CONFIG_KEYS = ("AGENT_MODEL", "BaseURL", "API_KEY")
AGENT_LIMIT_KEYS = ("AGENT_MAX_INPUT_TOKENS", "AGENT_MAX_OUTPUT_TOKENS")
CHAT_COMPLETIONS_PATH = "/chat/completions"


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def decode(value):
    def finite(number):
        result = float(number)
        if not math.isfinite(result):
            raise ValueError("Non-finite JSON number")
        return result

    return json.loads(value, parse_float=finite, parse_constant=finite)


class ModelError(RuntimeError):
    def __init__(self, message, *, retryable=False):
        super().__init__(message)
        self.retryable = retryable


class Model(Protocol):
    def complete(self, messages: list[dict], tools: list[dict], publish: Callable[[str], None]) -> dict: ...


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, location):
        return None


@dataclass(frozen=True)
class ApiyiModel:
    name: str
    key: str = field(repr=False)
    timeout: float = 70
    base_url: str = APIYI_BASE_URL
    custom_config: bool = False
    max_input_tokens: int | None = None
    max_output_tokens: int = 9000

    @property
    def token_reservation(self):
        return self.max_input_tokens + self.max_output_tokens if self.max_input_tokens else None

    @property
    def provider(self):
        host = urlsplit(self.base_url).hostname
        return {"api.apiyi.com": "apiyi", "api.deepseek.com": "deepseek", "tokease.cn": "tokease"}.get(host, host)

    @classmethod
    def from_agent_config(cls, values):
        raw_input, raw_output = (values.get(name) for name in AGENT_LIMIT_KEYS)
        try:
            max_input = int(raw_input) if raw_input is not None else None
            max_output = int(raw_output) if raw_output is not None else 9000
        except ValueError:
            raise ValueError("Agent token limits must be positive integers") from None
        if (max_input is not None and max_input < 1) or max_output < 1:
            raise ValueError("Agent token limits must be positive integers")
        limits = {"max_input_tokens": max_input, "max_output_tokens": max_output}
        if any(name in values for name in AGENT_CONFIG_KEYS):
            model, base_url, key = (values.get(name, "").strip() for name in AGENT_CONFIG_KEYS)
            if not all((model, base_url, key)) or any(c.isspace() for c in key):
                raise ValueError("Set AGENT_MODEL, BaseURL and API_KEY together for agent model calls")
            if any(c.isspace() for c in base_url):
                raise ValueError("BaseURL must be an HTTPS URL without credentials, query or fragment")
            url = urlsplit(base_url)
            if url.scheme != "https" or not url.hostname or any((url.username, url.password, "?" in base_url, "#" in base_url)):
                raise ValueError("BaseURL must be an HTTPS URL without credentials, query or fragment")
            base_url = base_url.rstrip("/").removesuffix(CHAT_COMPLETIONS_PATH)
            return cls(model, key, base_url=base_url, custom_config=True, **limits)
        return cls.from_env(values, **limits)

    @classmethod
    def from_env(cls, values=None, **limits):
        values = os.environ if values is None else values
        endpoint = values.get("APIYI_BASE_URL", APIYI_BASE_URL).rstrip("/")
        key = values.get("APIYI_API_KEY", "")
        if endpoint != APIYI_BASE_URL or not key or any(c.isspace() for c in key):
            raise ValueError("APIYI requires the approved HTTPS endpoint and a local API key")
        return cls(values.get("APIYI_MODEL") or "gpt-6.1-sol", key, **limits)

    def request_body(self, messages, tools):
        body = {"model": self.name, "messages": messages, "tools": tools,
                "stream": True, "stream_options": {"include_usage": True}}
        if self.custom_config and self.name.lower().startswith("deepseek-"):
            body.update(max_tokens=self.max_output_tokens, thinking={"type": "disabled"})
        else:
            body.update(max_completion_tokens=self.max_output_tokens, parallel_tool_calls=False)
        return body

    def complete(self, messages, tools, publish):
        body = self.request_body(messages, tools)
        request = Request(self.base_url + CHAT_COMPLETIONS_PATH, data=encode(body).encode(),
                          headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        try:
            with build_opener(NoRedirect()).open(request, timeout=self.timeout) as response:
                if response.headers.get_content_type() == "application/json":
                    raw = response.read(1_048_577)
                    if len(raw) > 1_048_576:
                        raise ModelError("Model response exceeded the size limit")
                    payload = decode(raw)
                    choice = payload["choices"][0]
                    message = verified_message(choice["message"], choice.get("finish_reason"))
                    if message["content"]:
                        publish(message["content"])
                    return message | {"usage": payload.get("usage")}
                return streamed_message(response, publish)
        except HTTPError as error:
            raise ModelError(f"Model service returned HTTP {error.code}",
                             retryable=error.code in {408, 429, 500, 502, 503, 504}) from None
        except (URLError, TimeoutError, OSError, HTTPException):
            raise ModelError("Model connection failed or timed out", retryable=True) from None
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ModelError("Model response format is invalid") from None


def verified_message(message, reason):
    content = message.get("content") or ""
    calls = message.get("tool_calls") or []
    if reason == "length":
        raise ModelError("Model response reached the completion token limit")
    if reason != ("tool_calls" if calls else "stop"):
        raise ModelError("Model did not finish a complete response", retryable=reason is None)
    if not isinstance(content, str) or not isinstance(calls, list):
        raise ModelError("Model returned invalid text or tool calls")
    ids = set()
    result = []
    for call in calls:
        identifier, function = call["id"], call["function"]
        if (call.get("type") != "function" or not isinstance(identifier, str) or not identifier
                or identifier in ids or not isinstance(function["name"], str) or not function["name"]
                or not isinstance(function["arguments"], str)):
            raise ModelError("Model returned an invalid tool call")
        ids.add(identifier)
        result.append({"id": identifier, "type": "function", "function": function})
    return {"role": "assistant", "content": content, **({"tool_calls": result} if result else {})}


def sse_packets(response):
    data = []
    total = 0
    for raw in iter(lambda: response.readline(1_048_577), b""):
        total += len(raw)
        if total > 1_048_576:
            raise ModelError("Model stream exceeded the size limit")
        line = raw.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        if not line and data:
            payload = "\n".join(data)
            data.clear()
            if payload == "[DONE]":
                return
            yield decode(payload)


def streamed_message(response, publish):
    content, calls, reason, usage = [], {}, None, None
    for packet in sse_packets(response):
        if "error" in packet:
            raise ModelError("Model service interrupted the stream", retryable=True)
        usage = packet.get("usage") or usage
        for choice in packet.get("choices", []):
            if choice.get("index", 0) != 0:
                continue
            delta = choice.get("delta") or {}
            if chunk := delta.get("content"):
                content.append(chunk)
                publish(chunk)
            for fragment in delta.get("tool_calls") or []:
                index = fragment["index"]
                if type(index) is not int or not 0 <= index < 256:
                    raise ModelError("Model returned an invalid tool index")
                call = calls.setdefault(index, {"id": "", "type": "function",
                                                "function": {"name": "", "arguments": ""}})
                if identifier := fragment.get("id"):
                    if call["id"] != identifier:
                        call["id"] += identifier
                if kind := fragment.get("type"):
                    call["type"] = kind
                function = fragment.get("function") or {}
                for key in ("name", "arguments"):
                    call["function"][key] += function.get(key) or ""
            reason = choice.get("finish_reason") or reason
    message = verified_message({"content": "".join(content), "tool_calls": [calls[i] for i in sorted(calls)]}, reason)
    return message | {"usage": usage}
