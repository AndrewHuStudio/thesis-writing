"""The same checkpoint must regenerate the exact request without another model call."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver
from langchain_core.messages import AIMessage

from graph.state import initial
from graph.workflow import build
from infrastructure.deepseek import DeepSeek
from research.verify_requests import verify


class Replay(TestCase):
    def test_replay_matches_then_detects_changed_prompt_without_writes(self):
        with TemporaryDirectory() as temp:
            task = Path(temp) / "thread"
            task.mkdir()
            (task / "mode").write_text("design")
            cfg = {"configurable": {"thread_id": task.name}}
            answer = AIMessage("", tool_calls=[dict(id="one", name="transfer",
                                args=dict(target="analyst", reason="核对房表"))])
            client = DeepSeek(task / "requests.sqlite")
            with SqliteSaver.from_conn_string(str(task / "graph.sqlite")) as db, \
                    patch("infrastructure.deepseek._credential", return_value="test"), \
                    patch("infrastructure.deepseek._send", return_value=answer):
                build(client, db).invoke(initial("PRIVATE_BRIEF", {}, [], "design"), cfg, interrupt_after=["lead"])
            before = {p: p.read_bytes() for p in task.iterdir()}
            with patch("infrastructure.deepseek._send", side_effect=AssertionError):
                rows = verify(task)
                self.assertEqual(len(rows), 1)
                self.assertTrue(rows[0]["matches"][-1])
                self.assertNotIn("PRIVATE_BRIEF", str(rows))
                with patch("graph.context.instructions", return_value="changed"):
                    changed = verify(task)[0]
                    self.assertFalse(changed["matches"][-1])
                    self.assertEqual(changed["differences"], ["system"])
            self.assertEqual(before, {p: p.read_bytes() for p in task.iterdir()})
            with sqlite3.connect(task / "requests.sqlite") as db:
                db.execute("UPDATE ds1_requests SET status='delivery_unknown'")
            self.assertEqual(verify(task)[0]["status"], "delivery_unknown")
