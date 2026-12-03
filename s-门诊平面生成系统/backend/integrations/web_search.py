"""Search public pages using Tencent Cloud Yuanbao Search."""

from datetime import datetime, timezone
from hashlib import sha256
import hmac
from http.client import HTTPException
import json
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from domain.inputs import DesignError
from integrations.ai import NoRedirect
from integrations.resources import ROOT, local_settings


SERVICE = "wsa"
HOST = "wsa.tencentcloudapi.com"
ACTION = "SearchPro"
VERSION = "2025-05-08"
CONTENT_TYPE = "application/json; charset=utf-8"
AUTH_FAILURE = "元宝搜索鉴权失败，请检查腾讯云密钥和搜索服务权限。"
RATE_LIMIT = "元宝搜索请求达到频率限制，请稍后重试。"
BAD_RESPONSE = "元宝搜索返回格式异常，本轮未能读取该请求的结果。"


def search_config():
    names = ("TENCENTCLOUD_SECRET_ID", "TENCENTCLOUD_SECRET_KEY")
    try:
        credentials = local_settings(ROOT, *names)
    except (OSError, UnicodeError):
        raise DesignError("本机搜索配置无法读取，请检查仓库根目录的 .env 文件。") from None
    missing = [name for name, value in zip(names, credentials) if not value]
    if missing:
        raise DesignError("元宝搜索缺少本机配置：" + "、".join(missing) + "。")
    if any(not value.isascii() or any(char.isspace() for char in value) for value in credentials):
        raise DesignError("元宝搜索的本机密钥格式无效。")
    return tuple(credentials)


def authorization(config, body, timestamp):
    secret_id, secret_key = config
    date = datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat()
    algorithm = "TC3-HMAC-SHA256"
    scope = f"{date}/{SERVICE}/tc3_request"
    headers = "content-type;host;x-tc-action"
    canonical = (f"POST\n/\n\ncontent-type:{CONTENT_TYPE}\nhost:{HOST}\n"
                 f"x-tc-action:{ACTION.lower()}\n\n{headers}\n{sha256(body).hexdigest()}")
    message = f"{algorithm}\n{timestamp}\n{scope}\n{sha256(canonical.encode()).hexdigest()}"
    date_key = hmac.digest(("TC3" + secret_key).encode(), date.encode(), "sha256")
    service_key = hmac.digest(date_key, SERVICE.encode(), "sha256")
    signing_key = hmac.digest(service_key, b"tc3_request", "sha256")
    signature = hmac.digest(signing_key, message.encode(), "sha256").hex()
    return f"{algorithm} Credential={secret_id}/{scope}, SignedHeaders={headers}, Signature={signature}"


def search_urls(config, query, site):
    body = json.dumps({"Query": query, "Site": site}, ensure_ascii=False).encode("utf-8")
    timestamp = int(time.time())
    request = Request(f"https://{HOST}/", data=body, headers={
        "Authorization": authorization(config, body, timestamp),
        "Content-Type": CONTENT_TYPE,
        "Host": HOST,
        "X-TC-Action": ACTION,
        "X-TC-Timestamp": str(timestamp),
        "X-TC-Version": VERSION,
    })
    try:
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            result = json.load(response)["Response"]
    except HTTPError as exc:
        exc.close()
        message = {401: AUTH_FAILURE, 403: AUTH_FAILURE, 429: RATE_LIMIT}.get(
            exc.code, "元宝搜索网页服务不可用，请稍后重试。")
        raise DesignError(message) from None
    except (OSError, HTTPException):
        raise DesignError("元宝搜索网页服务不可用，连接失败或超时。") from None
    except (KeyError, TypeError, ValueError):
        raise DesignError(BAD_RESPONSE) from None
    if not isinstance(result, dict):
        raise DesignError(BAD_RESPONSE)
    if "Error" in result:
        error = result["Error"]
        code = error.get("Code", "") if isinstance(error, dict) else ""
        if not isinstance(code, str):
            raise DesignError(BAD_RESPONSE)
        if code.startswith(("AuthFailure", "UnauthorizedOperation")):
            raise DesignError(AUTH_FAILURE)
        if code.startswith("RequestLimitExceeded"):
            raise DesignError(RATE_LIMIT)
        raise DesignError("元宝搜索拒绝了请求，请检查搜索服务状态和配额。")

    pages = result.get("Pages")
    # SearchPro omits Pages for no hits; require the successful response metadata.
    if "Pages" not in result and (
        isinstance(result.get("Query"), str)
        and result.get("Version") in ("lite", "standard", "flagship")
        and isinstance(result.get("RequestId"), str) and result["RequestId"]
        and not result.get("Msg")
    ):
        return []
    if not isinstance(pages, list):
        raise DesignError(BAD_RESPONSE)
    urls = []
    for page in pages:
        try:
            item = json.loads(page)
        except (TypeError, ValueError):
            continue
        if isinstance(item, dict) and isinstance(url := item.get("url"), str) and url.strip():
            urls.append(url.strip())
    if pages and not urls:
        raise DesignError(BAD_RESPONSE)
    return urls
