"""A static graph breakpoint must also look paused to readers of the exported record."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from langchain_core.messages import AIMessage

from app.session import execute
from graph.state import initial
from infrastructure.data import Denied


class Session(TestCase):
    def test_manual_pause_and_seal_without_new_provider_call(self):
        with TemporaryDirectory() as directory, patch("app.session.DeepSeek") as model:
            root = Path(directory)
            (root / "mode").write_text("design")
            client = model.return_value
            client.usage.return_value = {"requests": 1}
            client.invoke.return_value = AIMessage("", tool_calls=[dict(
                name="transfer", id="a", args={"target": "analyst", "reason": "核对任务范围"})])
            args = SimpleNamespace(command="run", pause_after="lead", reply=None)
            result = execute(root, args, initial("核对范围", {}, [], "design"))
            saved = json.loads((root / "result.json").read_bytes())
            self.assertEqual(result["status"], "paused")
            self.assertEqual(saved["status"], "paused")
            self.assertEqual(saved["role"], "analyst")
            (root / "stop").touch()
            args.command = "resume"
            with self.assertRaisesRegex(Denied, "thread_stopped"):
                execute(root, args, None)
            client.invoke.assert_called_once()

    def test_delivery_unknown_exports_last_safe_checkpoint_without_retry(self):
        with TemporaryDirectory() as directory, patch("app.session.DeepSeek") as model:
            root = Path(directory)
            (root / "mode").write_text("design")
            client = model.return_value
            client.invoke.side_effect = [
                AIMessage("", tool_calls=[dict(name="transfer", id="a",
                          args={"target": "analyst", "reason": "核对任务范围"})]),
                Denied("delivery_unknown")]
            args = SimpleNamespace(command="run", pause_after=None, reply=None)
            with self.assertRaisesRegex(Denied, "delivery_unknown"):
                execute(root, args, initial("核对范围", {}, [], "design"))
            saved = json.loads((root / "result.json").read_bytes())
            self.assertEqual((saved["turn"], saved["status"], saved["role"]), (1, "paused", "analyst"))
            self.assertEqual(saved["paused"], "delivery_unknown")
            self.assertEqual(client.invoke.call_count, 2)
