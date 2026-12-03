"""Upload entry point, source validation, and model-generated flow regressions."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docx import Document
from domain.floor_draft import refresh
from domain.inputs import DesignError
from run import main


def upload(request, online=True):
    output = StringIO()
    with patch("sys.stdin", StringIO(json.dumps(request))), redirect_stdout(output):
        code = main(["extract", "--pipe"] + (["--allow-api"] if online else []))
    return code, [json.loads(line) for line in output.getvalue().splitlines()]


def synthetic_floor(path, instruction, count=2):
    doc = Document()
    doc.add_paragraph("首层空间清单")

    def table(rows):
        grid = doc.add_table(rows=0, cols=len(rows[0]))
        for row in rows:
            for cell, text in zip(grid.add_row().cells, row):
                cell.text = text

    table([["部门或项目", "建面", "净面积", "说明"], ["M 门诊", "80", "60", "患者就诊"]])
    table([["空间", "数量", "净面积"], ["M01 湖蓝诊室", str(count), "16"],
           ["M02 琥珀诊室", "1", "16"], ["M03 采血室", "1", "12"]])
    doc.add_paragraph("使用场景")
    doc.add_paragraph("上午门诊　" + instruction)
    doc.save(path)


class UploadAnalysisTests(unittest.TestCase):
    def test_api_config_reads_one_model_setting_with_the_shared_default(self):
        from integrations.ai import api_config
        base = "https://api.apiyi.com/v1"
        with patch("integrations.ai.local_settings", return_value=(base, "test", "")) as settings:
            self.assertEqual(api_config(Path(".")), (base, "test", "gpt-6.1-sol"))
            settings.assert_called_once_with(Path("."), "APIYI_BASE_URL", "APIYI_API_KEY", "APIYI_MODEL")
            settings.return_value = (base, "test", "configured-model")
            self.assertEqual(api_config(Path(".")), (base, "test", "configured-model"))

    def test_structured_request_uses_a_format_supported_by_the_model(self):
        from integrations.ai import request_model
        for model, expected in (("gpt-6.1-sol", "json_schema"), ("deepseek-v4-flash", "json_object")):
            with self.subTest(model=model):
                config = ("https://test.invalid", "test", model)
                request = request_model(config, "只返回 JSON。", {"brief": "门诊任务书"}, structured_brief=True)
                body = json.loads(request.data)
                self.assertEqual(body["response_format"]["type"], expected)
                self.assertEqual(body["max_completion_tokens"], 8500)

    def test_model_reports_length_limit_separately_from_malformed_content(self):
        from integrations.ai import InvalidModelJSON, ask_json
        for finish, expected in [("length", "输出长度上限"), ("stop", "无法解析")]:
            response = {"choices": [dict(finish_reason=finish, message=dict(content='{"findings":'))]}
            with self.subTest(finish=finish), patch("integrations.ai.build_opener") as opener:
                opener.return_value.open.return_value = StringIO(json.dumps(response))
                with self.assertRaisesRegex(InvalidModelJSON, expected):
                    ask_json(("https://test.invalid", "test", "test-model"), "", {}, structured_brief=True)

    def test_failed_route_isolated_without_repeating_completed_work(self):
        from integrations.ai import InvalidModelJSON
        from agents.requirements.brief_analysis import interpret_upload
        sources = {"甲": "从候诊去甲诊室。", "乙": "从乙诊室回到候诊。"}
        calls, verified = [], []
        def respond(config, instruction, data, **kwargs):
            ref = data["focus"][0]
            calls.append((data["phase"], ref))
            finding = dict(source=ref, quote=sources[ref], title="去向", reading="核对候诊与诊室的联系。")
            if data["phase"] == "使用流线":
                self.assertEqual(data["sources"], {ref: sources[ref]})
                if ref == "甲":
                    raise InvalidModelJSON("回复被截断。")
                finding["paths"] = [dict(name="返回", steps=[dict(activity="离开诊室"), dict(activity="回到候诊")])]
            return {"findings": [finding]}
        draft = dict(spaces=[], site={"entries": []}, relations=[{"source": "甲"}],
                     route_tasks=[dict(source=r, name=r+"路线") for r in sources])
        with patch("integrations.ai.api_config", return_value=("test", "test", "test-model")), patch("integrations.ai.ask_json", side_effect=respond):
            with self.assertRaisesRegex(DesignError, "甲路线"):
                interpret_upload(sources, draft, on_verified=lambda model, items: verified.extend(items))
        self.assertEqual(calls, [("空间需求", "甲"), ("使用流线", "甲"), ("使用流线", "甲"), ("使用流线", "乙")])
        self.assertEqual([f["source"] for f in verified], ["甲", "乙"])

    def test_flow_failure_keeps_checked_readings_without_releasing_a_draft(self):
        from integrations.ai import InvalidModelJSON
        text = "采血后返回蓝色诊室。"
        finding = dict(source="文本行1", quote=text, title="复诊", reading="采血后返回诊室。")
        space = dict(findings=[finding], journeys=[dict(source="文本行1", quote=text, name="复诊路径")])
        bad = InvalidModelJSON("模型未返回完整可用的 JSON 解读。")
        with patch("integrations.ai.api_config", return_value=("test", "test", "test-model")), patch(
                "integrations.ai.ask_json", side_effect=[space, bad, bad]):
            code, events = upload(dict(brief=text, report_progress=True))
        self.assertNotEqual(code, 0)
        self.assertFalse(any(e["kind"] == "result" for e in events))
        self.assertIn("复诊路径", events[-1]["message"])
        checked = [item for event in events for item in event.get("verified_findings", [])]
        self.assertEqual(checked, [finding])

    @patch("integrations.ai.api_config", return_value=("test", "secret", "test-model"))
    @patch("integrations.ai.ask_json")
    def test_confirmed_paste_runs_model_against_this_text(self, ask, _):
        brief = "采血后去蓝色诊室复诊。"
        finding = dict(source="文本行1", quote="去蓝色诊室复诊", title="复诊地点",
                       reading="采血结束后应能到达蓝色诊室。", question="")
        ask.return_value = {"findings": [finding]}
        code, events = upload({"brief": brief, "report_progress": True})
        self.assertEqual(code, 0)
        self.assertEqual(ask.call_count, 1)
        self.assertEqual([tool for event in events for tool in event.get("tools", [])],
                         ["读取任务书文字", "解析设计边界", "interpret_brief"])
        self.assertEqual(ask.call_args.args[2]["sources"]["文本行1"], brief)
        result = events[-1]["agent_analysis"]
        self.assertEqual(result["model"], "test-model")
        self.assertEqual(result["findings"][0]["quote"], finding["quote"])
        self.assertEqual(result["findings"][0]["reading"], finding["reading"])
        self.assertFalse(any("secret" in str(e) for e in events))

    def test_online_failure_cannot_complete_as_a_rule_result(self):
        with patch("integrations.ai.api_config", side_effect=DesignError("模型不可用")):
            code, events = upload({"brief": "采血结束后请返回诊室。", "report_progress": True})
        self.assertNotEqual(code, 0)
        self.assertEqual(events[-1]["kind"], "error")
        self.assertFalse(any(e.get("status") == "completed" or e["kind"] == "result" for e in events))

    def test_false_citation_fails_and_offline_upload_never_calls_model(self):
        raw = dict(findings=[dict(source="文本行1", quote="未曾出现", title="位置", reading="靠近")])
        with patch("integrations.ai.api_config", return_value=("test", "secret", "model")), patch("integrations.ai.ask_json", return_value=raw) as ask:
            code, events = upload({"brief": "只有一个房间。"})
            self.assertNotEqual(code, 0)
            self.assertIn("逐字引用", events[-1]["message"])
            self.assertEqual(ask.call_count, 2)
            ask.reset_mock()
            code, events = upload({"brief": "只读取文字。", "report_progress": True}, online=False)
            self.assertEqual(code, 0)
            self.assertNotIn("agent_analysis", events[-1])
            self.assertNotIn("interpret_brief", [tool for event in events for tool in event.get("tools", [])])
            ask.assert_not_called()

    def test_generated_journey_survives_resume_and_quantities_stay_local(self):
        statement = "先去湖蓝诊室，采血后改到琥珀诊室看结果。"
        def reply(config, prompt, data, *, structured_brief):
            self.assertTrue(structured_brief)
            self.assertNotIn("paths", str(data))
            source = "正文段3"
            self.assertIn(statement, data["sources"][source])
            finding = dict(source=source, quote="改到琥珀诊室", title="复诊安排", reading="复诊改在另一间诊室。")
            if data["phase"] == "使用流线":
                finding["paths"] = [dict(name="上午复诊", steps=[
                    dict(activity="初诊", space_ids=["M01"]), dict(activity="采血", space_ids=["M03"]),
                    dict(activity="复诊", space_ids=["M02"])])]
            return {"findings": [finding]}

        with TemporaryDirectory() as tmp, patch("integrations.ai.api_config", return_value=("test", "secret", "model")), patch(
                "integrations.ai.ask_json", side_effect=reply), patch("domain.floor_draft.route_stages", side_effect=AssertionError):
            path = Path(tmp) / "program.docx"
            for count in (2, 1):
                synthetic_floor(path, statement, count)
                code, events = upload({"path": str(path), "report_progress": True})
                self.assertEqual(code, 0, events[-1])
                self.assertEqual([tool for event in events for tool in event.get("tools", [])],
                                 ["read_brief", "interpret_brief", "interpret_journeys"])
                draft = refresh(events[-1]["draft"])
                self.assertEqual(draft["area_account"]["scheduled_net_m2"], count * 16 + 28)
                last = draft["route_tasks"][0]["paths"][0]["steps"][-1]
                self.assertEqual(last["candidate_space_ids"], ["M02"])

    def test_unknown_room_and_future_return_reference_are_rejected(self):
        from agents.requirements.brief_analysis import candidate_paths
        for step in [dict(activity="复诊", space_ids=["Z99"]), dict(activity="复诊", same_as=1)]:
            with self.assertRaises(DesignError):
                candidate_paths([dict(name="就诊", steps=[step])], {"M01": "诊室"}, {})

    def test_agent_can_discover_a_journey_without_schedule_headings(self):
        text = "患者先领取编号，再到紫藤诊间复诊。"
        ref = "文本行1"
        finding = dict(source=ref, quote="到紫藤诊间复诊", title="复诊", reading="领取编号后进入紫藤诊间。")
        discovered = dict(source=ref, quote=text, name="领取编号后复诊")
        path = dict(name="复诊", steps=[dict(activity="领取编号"), dict(activity="到紫藤诊间复诊")])
        with patch("integrations.ai.api_config", return_value=("test", "secret", "model")), patch("integrations.ai.ask_json", side_effect=[
                dict(findings=[finding], journeys=[discovered]), dict(findings=[dict(finding, paths=[path])])]):
            code, events = upload(dict(brief=text))
        self.assertEqual(code, 0, events[-1])
        self.assertEqual(events[-1]["agent_analysis"]["findings"][-1]["paths"][0]["steps"][1]["activity"], "到紫藤诊间复诊")
