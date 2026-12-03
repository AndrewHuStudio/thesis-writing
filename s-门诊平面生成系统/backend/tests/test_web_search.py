"""SearchPro response handling, including the observed no-hit response shape."""

from io import BytesIO
import json
import unittest
from unittest.mock import patch

from domain.inputs import DesignError
from integrations.web_search import BAD_RESPONSE, search_urls
from tools.floor_cases import recommend_cases


CONFIG = ("test-id", "test-key")


def response(**fields):
    return BytesIO(json.dumps({"Response": fields}).encode())


def no_hits():
    # Live SearchPro responses omit Pages when a site search has no matches.
    return response(RequestId="test-request", Query="医院 门诊 平面", Version="flagship")


class WebSearchTests(unittest.TestCase):
    def test_no_hit_response_without_pages_returns_empty_urls(self):
        with patch("integrations.web_search.build_opener") as opener:
            opener.return_value.open.return_value = no_hits()
            self.assertEqual(search_urls(CONFIG, "医院 门诊 平面", "archdaily.com"), [])

    def test_no_hits_do_not_report_search_failure_or_read_projects(self):
        with patch("tools.floor_cases.search_config", return_value=CONFIG), patch(
            "integrations.web_search.build_opener"
        ) as opener, patch("tools.floor_cases.read_case") as read:
            opener.return_value.open.side_effect = lambda *args, **kwargs: no_hits()
            result = recommend_cases({})
        read.assert_not_called()
        self.assertEqual(result["options"], [])
        self.assertEqual(result["gaps"], ["本轮未找到可核对的建筑案例项目页。"])

    def test_mixed_hits_and_no_hits_keep_case_without_false_search_failure(self):
        url = "https://www.gooood.cn/verified-project.htm"
        case = dict(name="门诊项目", url=url, highlight="门诊入口连接公共候诊区。", source="project_page")

        def result_for(request, **kwargs):
            if json.loads(request.data)["Site"] == "gooood.cn":
                return response(Pages=[json.dumps({"url": url})])
            return no_hits()

        with patch("tools.floor_cases.search_config", return_value=CONFIG), patch(
            "integrations.web_search.build_opener"
        ) as opener, patch("tools.floor_cases.read_case", return_value=case):
            opener.return_value.open.side_effect = result_for
            result = recommend_cases({})
        self.assertEqual([row["url"] for row in result["options"]], [url])
        self.assertEqual(result["gaps"], ["本轮核对了 1 个在线项目页。"])

    def test_malformed_or_flagged_response_is_not_treated_as_no_hits(self):
        invalid = [
            {},
            dict(RequestId="test-request"),
            dict(RequestId="test-request", Query="医院", Version="unknown"),
            dict(RequestId="", Query="医院", Version="flagship"),
            dict(RequestId="test-request", Query=None, Version="flagship"),
            dict(RequestId="test-request", Query="医院", Version="flagship", Msg="hit black query"),
            dict(RequestId="test-request", Query="医院", Version="flagship", Pages=None),
            dict(Pages={}),
            dict(Pages=["not json"]),
        ]
        for fields in invalid:
            with self.subTest(fields=fields), patch("integrations.web_search.build_opener") as opener:
                opener.return_value.open.return_value = response(**fields)
                with self.assertRaisesRegex(DesignError, BAD_RESPONSE):
                    search_urls(CONFIG, "医院", "gooood.cn")


if __name__ == "__main__":
    unittest.main()
