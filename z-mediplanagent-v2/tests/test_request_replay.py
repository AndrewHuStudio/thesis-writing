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

    def test_cached_incomplete_reply_is_not_sent_twice(self):
        from infrastructure.data import Denied
        from graph.workflow import role_node, TEAMS
        from agents.lead.tools import TOOLS

        with TemporaryDirectory() as folder, patch("infrastructure.deepseek._credential", return_value="test"), \
                patch("infrastructure.deepseek._send") as send:
            cfg = {"configurable": {"thread_id": "case"}}
            state = initial("核对需求", {}, [], "design")
            client = DeepSeek(Path(folder) / "requests.sqlite")
            action = role_node(client, "lead", TEAMS["design"], TOOLS)
            send.side_effect = [Denied("incomplete_response"), AIMessage("", tool_calls=[
                dict(name="transfer", id="new", args={"target": "analyst", "reason": "核对需求"})])]
            first = action(state, cfg)
            cached = action(state, cfg)
            self.assertEqual(first.update, cached.update)
            send.assert_called_once()
            result = action(state | cached.update, cfg)
            self.assertEqual(result.goto, "analyst")
            self.assertEqual(result.update["turn"], 2)
            stats = client.usage("case")
            self.assertEqual((stats["failed"], stats["succeeded"], stats["requests"]), (1, 1, 2))
            self.assertEqual(send.call_count, 2)
            self.assertNotEqual(send.call_args_list[0].args[0], send.call_args_list[1].args[0])
