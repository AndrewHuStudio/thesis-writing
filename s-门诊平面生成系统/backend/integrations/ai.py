"""Narrow APIYI calls; keep documents and project geometry out of the HTTP request."""

import json
from http.client import RemoteDisconnected
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from domain.inputs import DesignError
from integrations.resources import local_settings


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, location):
        return None


def api_config(root):
    base, key, model = local_settings(root, "APIYI_BASE_URL", "APIYI_API_KEY", "APIYI_MODEL")
    if base.rstrip("/") != "https://api.apiyi.com/v1" or not key or any(character.isspace() for character in key):
        raise DesignError("Configure APIYI_BASE_URL and APIYI_API_KEY locally before allowing API calls")
    return base.rstrip("/"), key, model or "gpt-6.1-sol"


def request_model(config, instruction, data, stream=False, *, structured_brief=False):
    base, key, model = config
    body = {"model": model, "messages": [{"role": "system", "content": instruction},
                                         {"role": "user", "content": json.dumps(data, ensure_ascii=False)}],
            "max_completion_tokens": 4500}
    if stream:
        body["stream"] = True
    if structured_brief:
        body.update(response_format={"type": "json_object"}, max_completion_tokens=8500)
        if model == "gpt-6.1-sol":
            # APIYI rejects JSON object mode for this model when the input data lacks a JSON instruction.
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "mediplan_result", "strict": False, "schema": {"type": "object"}},
            }
        if "deepseek" in model.lower():
            body["reasoning_effort"] = "low"
    return Request(base + "/chat/completions", data=json.dumps(body).encode("utf-8"),
                      headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})


class InvalidModelJSON(DesignError):
    """The provider answered but its output cannot be used as a complete JSON object."""


def ask_json(config, instruction, data, *, structured_brief=False):
    request = request_model(config, instruction, data, structured_brief=structured_brief)
    try:
        for attempt in range(2 if structured_brief else 1):
            try:
                with build_opener(NoRedirect()).open(request, timeout=140 if structured_brief else 70) as response:
                    payload = json.load(response)
                break
            except RemoteDisconnected:
                if attempt or not structured_brief:
                    raise DesignError("模型服务断开连接，未返回结果。请重试。") from None
        choice = payload["choices"][0]
        if structured_brief and choice.get("finish_reason") != "stop":
            if choice.get("finish_reason") == "length":
                raise InvalidModelJSON("模型达到输出长度上限，回复被截断。")
            raise InvalidModelJSON("模型服务未确认本次回复已完整结束。")
        content = choice["message"]["content"].strip()
        if content.startswith("```") and content.endswith("```"):
            content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        result = json.loads(content)
        if not isinstance(result, dict):
            raise ValueError("Expected an object")
        return result
    except DesignError:
        raise
    except HTTPError as exc:
        raise DesignError(f"APIYI returned HTTP {exc.code}; no API response content was logged") from None
    except (URLError, TimeoutError):
        raise DesignError("APIYI connection failed or timed out") from None
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        if structured_brief:
            raise InvalidModelJSON("模型回复无法解析为完整的 JSON 对象。") from None
        raise DesignError("APIYI did not return a usable JSON object; no response content was logged") from None
