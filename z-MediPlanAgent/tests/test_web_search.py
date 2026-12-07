import json
from types import SimpleNamespace

import pytest

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from core.tools import RESULT_LIMIT, ToolError
from tools import web_search


def install(monkeypatch, response):
    requests = []

    def search(request):
        requests.append(json.loads(request.to_json_string()))
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(to_json_string=lambda: json.dumps(response, ensure_ascii=False))

    monkeypatch.setattr(web_search, "credentials", lambda: ("secret-fixture-id", "secret-fixture-key"))
    monkeypatch.setattr(web_search, "create_client", lambda *_: SimpleNamespace(SearchPro=search))
    return requests


def test_site_content_image_and_provenance(monkeypatch):
    relevant = {
        "title": "医院门诊案例",
        "url": "https://projects.example.com/case",
        "passage": "大厅连接候诊及诊区",
        "content": "本页正文 secret-fixture-key",
        "pics": [{"caption": "门诊平面", "origin_url": "https://cdn.example.com/plan.png"},
                 {"origin_url": "javascript:invalid"}],
        "score": 0.9,
    }
    requests = install(monkeypatch, {
        "RequestId": "real-identifier", "Version": "flagship",
        "Pages": [json.dumps(relevant), json.dumps(relevant),
                  json.dumps({"title": "域外结果", "url": "https://example.com.other.net/other"}),
                  json.dumps({"url": "https://example.com/no-text"})],
    })
    result = web_search.search_external_cases({"query": "门诊布局", "site": "https://example.com/catalog"})
    assert requests[0]["Site"] == "example.com"
    assert requests[0]["NeedContent"] is True
    assert requests[0]["Cnt"] == 10
    assert result["status"] == "ok" and result["request_id"] == "real-identifier"
    relevant_hit, empty_hit = result["results"]
    assert relevant_hit["url"] == relevant["url"]
    assert relevant_hit["images"] == [{"url": "https://cdn.example.com/plan.png", "caption": "门诊平面"}]
    assert relevant_hit["content_status"] == "returned_excerpt" and "[redacted]" in relevant_hit["content_excerpt"]
    assert empty_hit["content_status"] == empty_hit["images_status"] == "unavailable"


def test_empty_and_sdk_error_are_distinct_and_safe(monkeypatch, caplog):
    install(monkeypatch, {"RequestId": "empty-id", "Pages": [], "Version": "flagship"})
    result = web_search.search_external_cases({"query": "虚构项目", "site": "example.invalid", "include_content": False})
    assert result["status"] == "no_match" and result["results"] == []
    assert result["request_id"] == "empty-id"

    install(monkeypatch, web_search.TencentCloudSDKException(
        "AuthFailure.SecretIdNotFound", "secret-fixture-id secret-fixture-key", "error-id",
    ))
    failure = web_search.search_external_cases({"query": "医院案例"})
    assert failure["status"] == "unavailable" and failure["results"] == []
    assert failure["error_code"] == "AuthFailure.SecretIdNotFound"
    assert failure["request_id"] == "error-id"
    assert "secret-fixture" not in json.dumps(failure) + caplog.text


def test_query_bounds_do_not_drop_citable_results_silently_at_core(monkeypatch):
    long_url = "https://images.example.com/" + "a" * 1900
    rows = [{"title": "医院" * 150, "url": f"https://example.com/{i}", "passage": "案例" * 500,
             "content": "正文" * 1500, "pics": [{"origin_url": long_url + str(j)} for j in range(3)]}
            for i in range(6)]
    install(monkeypatch, {"RequestId": "bounded", "Pages": [json.dumps(row) for row in rows]})
    result = web_search.search_external_cases({"query": "医院案例", "limit": 6})
    assert 0 < len(result["results"]) < len(rows)
    assert len(json.dumps(result, ensure_ascii=False).encode()) < RESULT_LIMIT


def test_missing_credentials_and_invalid_site(monkeypatch):
    monkeypatch.setattr(web_search, "credentials", lambda: ("", ""))
    assert web_search.search_external_cases({"query": "医院"})["error_code"] == "missing_credentials"
    with pytest.raises(ToolError, match="one website"):
        web_search.search_external_cases({"query": "医院", "site": "archdaily.com|example.com"})


def test_only_analyst_can_use_read_only_external_search():
    tool = web_search.SEARCH_EXTERNAL_CASES
    assert tool.name in ANALYST.tools
    assert tool.publishes is None
    assert all(tool.name not in role.tools for role in (LEAD, TOPOLOGY, LAYOUT, REVIEWER))
