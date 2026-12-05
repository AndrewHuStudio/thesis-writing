"""JSON decisions via the project's existing APIYI account."""
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ModelError(Exception):
    pass


class Model:
    def __init__(self):
        settings = {}
        if file := os.environ.get("MEDIPLAN_ENV_FILE"):
            for line in Path(file).read_text(encoding="utf-8-sig").splitlines():
                key, sep, value = line.partition("=")
                if sep:
                    settings[key.strip()] = value.strip().strip('"').strip("'")
        settings.update(os.environ)
        self.key = settings.get("APIYI_API_KEY")
        self.name = settings.get("APIYI_MODEL") or "gpt-6.1-sol"
        if not self.key or settings.get("APIYI_BASE_URL", "https://api.apiyi.com/v1").rstrip("/") != "https://api.apiyi.com/v1":
            raise ModelError("请配置 APIYI_API_KEY 和项目使用的 APIYI 服务地址")
        try:
            self.timeout = int(settings.get("MEDIPLAN_MODEL_TIMEOUT", "100"))
        except ValueError:
            raise ModelError("MEDIPLAN_MODEL_TIMEOUT 需要用整数秒表示") from None
        if not 1 <= self.timeout <= 300:
            raise ModelError("MEDIPLAN_MODEL_TIMEOUT 需要介于 1 至 300 秒")

    def __call__(self, instructions, context):
        body = {"model": self.name, "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ], "max_completion_tokens": 2400, "response_format": {
            "type": "json_schema", "json_schema": {
                "name": "decision", "strict": False, "schema": {"type": "object"}
            }}}
        request = Request("https://api.apiyi.com/v1/chat/completions",
                          data=json.dumps(body).encode(), headers={
                              "Content-Type": "application/json", "Authorization": "Bearer " + self.key})
        try:
            with build_opener(NoRedirect()).open(request, timeout=self.timeout) as response:
                choice = json.load(response)["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ModelError("模型输出未完成")
            value = json.loads(choice["message"]["content"])
            if not isinstance(value, dict):
                raise ValueError("expected JSON object")
            return value
        except HTTPError as error:
            raise ModelError(f"模型服务 HTTP {error.code}") from None
        except (TimeoutError, URLError, OSError, KeyError, IndexError, TypeError, ValueError) as error:
            raise ModelError(f"模型请求或结果读取失败 ({type(error).__name__})") from None
