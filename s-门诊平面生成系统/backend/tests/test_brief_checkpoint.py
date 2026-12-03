"""Exercise failure and resumption across independent upload calls."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from agents.requirements.brief_intake import extract_upload
from domain.inputs import DesignError
from integrations.ai import InvalidModelJSON
from orchestration.coordinator import coordinate_turn


class BriefCheckpointTests(unittest.TestCase):
    def test_five_routes_third_fails_then_only_failed_batch_is_requested(self):
        lines = [f"第{i}组先登记，随后到对应窗口。" for i in range(1, 6)]
        request = dict(brief="\n".join(lines), report_progress=True)
        failed = True
        calls, events = [], []

        def model(_, prompt, data, **kwargs):
            ref = data["focus"][0] if data["focus"] else "文本行1"
            calls.append((data["phase"], ref))
            findings = [dict(source=key, quote=line, title=key, reading="登记后需到达相应窗口。")
                        for key, line in data["sources"].items()]
            if data["phase"] == "空间需求":
                return dict(findings=findings, journeys=[dict(source=x["source"], quote=x["quote"], name=x["title"])
                                                        for x in findings])
            if failed and ref == "文本行3":
                raise InvalidModelJSON("模拟第三条流线响应中断")
            findings[0]["paths"] = [dict(name="登记后到窗口", steps=[dict(activity="登记"), dict(activity="到窗口")])]
            return dict(findings=findings)

        def finish(config, instructions, data, publish, *, reader):
            return reader(iter(["final\n", "已核对本轮工具回执。"]), publish)

        source = dict(message="读取本次任务书并整理全部流线。", upload=request)
        with patch("integrations.ai.api_config", return_value=("local", "test", "fixture")), patch(
                "integrations.ai.ask_json", side_effect=model), patch("orchestration.coordinator.stream_chat", side_effect=finish):
            reply, state = coordinate_turn(None, source, events.append)
            self.assertEqual(reply["status"], "partial")
            self.assertIn("第三条流线", reply["message"])
            self.assertFalse(any(e.get("status") == "completed" for e in events))
            checkpoint = next(e["analysis_checkpoint"] for e in reversed(events) if "analysis_checkpoint" in e)
            self.assertEqual(state["analysis"], checkpoint)
            self.assertTrue(checkpoint["partial"])
            self.assertEqual(len(checkpoint["findings"]), 9)
            self.assertEqual(len(checkpoint["batches"]), 5)
            failed = False
            calls.clear()
            reply, state = coordinate_turn(None, dict(source, analysis=checkpoint), events.append)
            self.assertEqual(reply["status"], "completed")
            complete = state["analysis"]
            self.assertEqual(calls, [("使用流线", "文本行3")])
            self.assertFalse(complete["partial"])
            self.assertEqual(len(complete["findings"]), 10)
            self.assertEqual([x["source"] for x in complete["findings"] if "paths" in x],
                             [f"文本行{i}" for i in range(1,6)])
            # Previously valid batches still undergo source and path validation.
            damaged = deepcopy(checkpoint)
            damaged["batches"][1]["findings"][0]["quote"] = "不存在的引文"
            calls.clear()
            extract_upload(dict(request, analysis=damaged), True, events.append)
            self.assertEqual(calls, [("使用流线", "文本行1"), ("使用流线", "文本行3")])
            calls.clear()
            extract_upload(dict(request, brief=request["brief"] + "。", analysis=checkpoint), True, events.append)
            self.assertEqual(len(calls), 6)
