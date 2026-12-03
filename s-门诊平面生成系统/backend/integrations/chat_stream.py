"""Stream user-facing replies while buffering structured edits until complete."""

import json
from itertools import chain
from urllib.error import HTTPError, URLError
from urllib.request import build_opener

from integrations.ai import InvalidModelJSON, NoRedirect, request_model
from domain.inputs import DesignError


class ModelConnectionError(DesignError):
    """The model transport failed; callers may retry an unstarted response."""


class IncompleteModelReply(DesignError):
    """The model transport ended without a complete response."""


def content_chunks(response):
    if response.headers.get_content_type() == "application/json":
        choice = json.load(response)["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise IncompleteModelReply("模型回复未完整返回。")
        yield choice["message"]["content"]
        return
    stopped = False
    data = []
    for line in response:
        line = line.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
        if line or not data:
            continue
        event = "\n".join(data)
        data.clear()
        if event == "[DONE]":
            break
        packet = json.loads(event)
        if "error" in packet:
            raise DesignError("模型服务中断了本次回复。")
        for choice in packet.get("choices", []):
            if choice.get("index", 0) != 0:
                continue
            chunk = choice["delta"].get("content")
            if chunk:
                yield chunk
            reason = choice.get("finish_reason")
            if reason is not None:
                if reason != "stop":
                    raise IncompleteModelReply("模型回复未完整返回。")
                stopped = True
    if not stopped:
        raise IncompleteModelReply("模型回复中断，请重试。")


def publish_text(first, remaining, publish, *, trim_end=False):
    parts = []
    whitespace = ""
    for chunk in chain((first,), remaining):
        if trim_end:
            value = whitespace + chunk
            chunk = value.rstrip()
            whitespace = value[len(chunk):]
        if chunk:
            publish(chunk)
            parts.append(chunk)
    message = "".join(parts)
    if not message.strip():
        raise DesignError("模型返回了空回复。")
    return {"action": "message", "message": message}


def plain_body(raw):
    if raw.startswith(("TEXT ", "TEXT：", "TEXT:")):
        raw = raw[4:].lstrip()
    return raw.lstrip("：:").lstrip()


def read_reply(chunks, publish):
    # A fixed first line separates conversational text from the private edit JSON.
    prefix = "TEXT\n"
    buffer = ""
    chunks = iter(chunks)
    for chunk in chunks:
        buffer += chunk
        trimmed = buffer.lstrip().replace("\r\n", "\n", 1)
        if trimmed.startswith(prefix):
            return publish_text(trimmed[len(prefix):], chunks, publish)
        if prefix.startswith(trimmed) or trimmed == "TEXT\r":
            continue
        if trimmed.startswith(("{", "[", "`")):
            buffer += "".join(chunks)
            break
        body = plain_body(buffer.lstrip())
        if body:
            return publish_text(body, chunks, publish, trim_end=True)
    raw = buffer.strip()
    if raw.startswith("```") and raw.endswith("```"):
        raw = raw.split("\n", 1)[-1][:-3].strip()
    if raw and not raw.startswith(("{", "[", "`")):
        # Some providers omit the TEXT line for a short conversational answer.
        return publish_text(plain_body(raw), (), publish, trim_end=True)
    action = json.loads(raw)
    if not isinstance(action, dict):
        raise ValueError("Expected an action")
    return action


def stream_object(config, instruction, data):
    def read(chunks, _publish):
        try:
            result = json.loads("".join(chunks))
        except (json.JSONDecodeError, IncompleteModelReply) as exc:
            raise InvalidModelJSON("首层草稿未完整返回，请重交紧凑 JSON。") from exc
        if not isinstance(result, dict):
            raise InvalidModelJSON("首层草稿需要 JSON 对象。")
        return result

    return stream_chat(config, instruction, data, None, reader=read, structured_brief=True)


def stream_chat(config, instruction, data, publish, *, reader=read_reply, structured_brief=False):
    request = request_model(config, instruction, data, stream=True, structured_brief=structured_brief)
    try:
        with build_opener(NoRedirect()).open(request, timeout=140 if structured_brief else 70) as response:
            return reader(content_chunks(response), publish)
    except HTTPError as exc:
        raise DesignError(f"模型服务返回 HTTP {exc.code}。") from None
    except (URLError, TimeoutError, ConnectionError) as exc:
        if isinstance(getattr(exc, "reason", exc), TimeoutError):
            raise ModelConnectionError("等待模型服务响应超时，请重新发送这条消息。") from None
        raise ModelConnectionError("模型服务连接失败，请检查网络或代理后重试。") from None
    except DesignError:
        raise
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise DesignError("模型回复格式异常，请重试。") from None
