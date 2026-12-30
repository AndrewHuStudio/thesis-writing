import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.context import COMPACT_AT, CONTEXT_LIMIT, WORKING_LABEL, prepare_context
from core.model import decode, encode
from core.runtime import Agent, Runtime
from core.store import Store
from core.tools import Tool, object_schema
from mediplan import continue_graph, graph_config
from test_runtime import ToolCheck, call
from core.model import ApiyiModel
from core.tools import ToolError


class ContextTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "project.sqlite3"
        self.store = Store(self.path)
        self.config = graph_config(str(uuid4()))
        self.tool = Tool("inspect", "Inspect a synthetic design", object_schema(),
                         lambda _: {"report": "查" * 14_000})
        self.agent = Agent("lead", "Coordinate", "lead", tools=("inspect",), read_keys=("schedule",))

    def run_graph(self, model, graph_input, **limits):
        with SqliteSaver.from_conn_string(str(self.path)) as saver, tracing_context(enabled=False):
            graph = Runtime(model, self.store, (self.agent,), (self.tool,), load_prompt=lambda _: "Coordinate.",
                            retry_delay=0, **limits).graph("lead", checkpointer=saver)
            events = list(graph.stream(graph_input, self.config, stream_mode="custom", durability="sync"))
            return graph.get_state(self.config), events

    def test_large_artifact_pages_are_previewed_while_latest_page_remains_complete(self):
        self.store.seed({"schedule": ["室" * 75] * 800})
        check = self.check()
        original = []
        for offset in range(0, 700, 100):
            original.append(check.accepted("read_artifact", key="schedule", revision=1, offset=offset, limit=200))
        prepared = self.prepare(check)
        self.assertGreater(prepared.previewed_receipts, 0)
        self.assertEqual(prepared.compacted_messages, 0)
        self.assertLess(prepared.request_bytes, COMPACT_AT)
        sent = [decode(item["content"]) for item in prepared.messages if item["role"] == "tool"]
        self.assertEqual(sent[0]["artifacts"], [{"key": "schedule", "revision": 1}])
        self.assertEqual(sent[0]["next_offset"], original[0]["next_offset"])
        self.assertTrue(original[0]["items"])
        self.assertEqual(sent[-1]["data"], original[-1])

    def check(self, kind="conversation", **scope):
        runtime = Runtime(None, self.store, (self.agent,), (self.tool,), load_prompt=lambda _: "Coordinate.")
        check = ToolCheck(runtime, "lead", kind, **scope)
        check.state["messages"].append({"role": "user", "content": "Keep the north entry. Read schedule."})
        return check

    def prepare(self, check):
        return prepare_context(dict(role="system", content="Coordinate."), check.state["messages"], [],
                               task_start=0, read_keys=("schedule",), working=check.state.get("working_context"))

    def test_compaction_keeps_receipts_and_original_evidence(self):
        check = self.check()
        for _ in range(6):
            check.accepted("inspect")
        prepared = self.prepare(check)
        self.assertGreater(prepared.original_bytes, COMPACT_AT)
        self.assertLess(prepared.request_bytes, COMPACT_AT)
        self.assertGreater(prepared.compacted_messages, 0)
        self.assertEqual(len(check.state["evidence"]), 6)
        self.assertTrue(all(len(item["receipt"]["data"]["report"]) == 14000 for item in check.state["evidence"]))

    def test_final_guard_counts_required_user_text_and_tool_definitions(self):
        history = [{"role": "user", "content": "诊" * 15_000}] * 4
        tools = [{"type": "function", "function": {"name": "review", "description": "s" * 13_000}}]
        system = {"role": "system", "content": "Read confirmed conditions."}
        context = prepare_context(system, history, tools, task_start=0, read_keys=())
        self.assertEqual(context.messages, [system, *history])
        self.assertGreater(context.request_bytes, CONTEXT_LIMIT)

    def test_context_protection_pauses_before_transport_and_keeps_same_work(self):
        model = ApiyiModel("context-test", "unused")
        with patch("core.runtime.CONTEXT_LIMIT", 1), patch("core.model.build_opener") as opener:
            paused, _ = self.run_graph(model, {"goal": "Analyze the supplied scope.", "task_type": "conversation"})
            self.assertEqual(paused.values["stop_reason"], "context_limit")
            self.assertTrue(paused.interrupts)
            ready, command = continue_graph(paused, None)
            self.assertTrue(ready)
            resumed, _ = self.run_graph(model, command)
            self.assertEqual(resumed.values["work_id"], paused.values["work_id"])
            self.assertEqual(resumed.values["stop_reason"], "context_limit")
            opener.assert_not_called()

    def test_scope_prioritizes_older_relevant_exchanges_under_pressure(self):
        history = [{"role": "user", "content": "Read the requested schedule."}]
        for number, key in enumerate(("schedule", "backup", "backup", "backup", "backup", "backup")):
            call_id = f"read_{number}"
            history.extend([
                dict(role="assistant", content="a" * 31_000,
                     tool_calls=[call("read_artifact", {"key": key, "revision": 1}, identifier=call_id)]),
                {"role": "tool", "tool_call_id": call_id, "content": encode({"tool": "read_artifact", "call_id": call_id,
                    "ok": True, "data": {"artifact": {"key": key, "revision": 1}, "items": [number]}})},
            ])
        prepared = prepare_context({"role": "system", "content": "Coordinate."}, history, [], task_start=0,
                                   read_keys=("schedule", "backup"), scope={"keys": ["schedule"]})
        self.assertGreater(prepared.original_bytes, COMPACT_AT)
        self.assertLess(prepared.request_bytes, COMPACT_AT)
        sent = {item["tool_call_id"] for item in prepared.messages if item["role"] == "tool"}
        self.assertIn("read_0", sent)
        self.assertIn("read_5", sent)
        self.assertLess(len(sent - {"read_0"}), 4)

    def test_working_notes_require_a_source_and_cannot_replace_execution_evidence(self):
        self.store.seed({"schedule": ["R01"]})
        check = self.check("read_state", keys=["schedule"])
        check.rejected("invalid_context_source", "record_context", confirmed_requirements=["West entry."])
        check.accepted("record_context", confirmed_requirements=["Keep the north entry."], pending=["Read schedule"])
        self.assertEqual(check.state["evidence"], [])
        with self.assertRaises(ToolError):
            check.completion()
        restored = next(decode(item["content"][len(WORKING_LABEL):]) for item in self.prepare(check).messages
                        if item["content"].startswith(WORKING_LABEL))
        self.assertEqual(restored["pending"], ["Read schedule"])
        self.assertEqual(restored["confirmed_requirements"][0]["message_number"], 1)
        check.accepted("read_state", keys=["schedule"])
        check.accepted("record_context", pending=[], decisions=["Keep the north entry"])
        check.completion()
        self.assertEqual(check.state["working_context"]["pending"], [])
        self.assertEqual([item["tool"] for item in check.state["evidence"]], ["read_state"])
        self.assertNotIn("working_context", self.check().state)
