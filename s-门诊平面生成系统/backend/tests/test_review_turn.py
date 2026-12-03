"""Exercise the Rhino pipe trace without contacting a model or LangSmith."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from domain.inputs import DesignError
from review_turn import panel_error, save, summary
from run import main


class ReviewTurnTests(unittest.TestCase):
    def test_failed_delegation_and_actual_coordinate_node_match_the_panel_turn(self):
        source = {"message": "缺少规模资料，请代拟首层草稿。", "client_actions": True}
        decisions = iter(["propose_floor\n编制首层。", "final\n拟稿没有完成。"])

        def model(config, prompt, data, publish, *, reader):
            return reader(iter([next(decisions)]), publish)

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            request = str(uuid4())
            save(folder / "turn.json", {"id": str(uuid4()), "input": source["message"]})
            save(folder / (request + ".json"), {"started": "2026-12-03T00:00:00Z", "operation": "coordinate", "request": source})
            output = StringIO()
            with patch.dict("os.environ", MEDIPLAN_REVIEW_LOG=str(folder / (request + ".jsonl"))), \
                    patch("sys.stdin", StringIO(json.dumps(source))), redirect_stdout(output), \
                    patch("run.api_config", return_value=None), patch("orchestration.coordinator.stream_chat", side_effect=model), \
                    patch("orchestration.coordinator.invoke_action", side_effect=DesignError("模型连接中断")) as action:
                self.assertEqual(main(["coordinate", "--pipe", "--allow-api"]), 0)
            action.assert_called_once()
            result = json.loads(output.getvalue().splitlines()[-1])
            self.assertEqual(result["status"], "failed")
            save(folder / (request + "-end.json"), {"status": result["status"]})
            panel = {"rows": [{"kind": "reply", "value": result["message"]}]}
            save(folder / "panel.json", panel)
            report = summary(folder)
            self.assertIn("模型连接中断", report["rows"][0]["value"])
            call, = report["calls"]
            self.assertEqual(call["status"], "failed")
            self.assertEqual([s["node"] for s in call["steps"] if "node" in s], ["coordinate"])
            self.assertTrue(any(s.get("action") == "propose_floor" and s.get("reason") == "模型连接中断" for s in call["steps"]))
            self.assertEqual(panel_error(panel, [call]), "failed")

    def test_snapshot_and_unfinished_call_cannot_supply_historical_nodes(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            save(folder / "turn.json", {"kind": "panel_snapshot", "input": "恢复对话"})
            save(folder / "panel.json", {"transcript": "已有面板记录"})
            report = summary(folder)
            self.assertEqual(report["snapshot_transcript"], "已有面板记录")
            self.assertEqual(report["calls"], [])
            save(folder / (str(uuid4()) + ".json"), {"operation": "run", "request": {}, "started": "2026-12-03T00:00:00Z"})
            call, = summary(folder)["calls"]
            self.assertEqual((call["status"], call["steps"]), ("unconfirmed", []))
