import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langsmith import tracing_context

from core.context import COMPACT_AT, CONTEXT_LIMIT, HISTORY_LABEL, WORKING_LABEL, prepare_context
from core.model import decode, encode
from core.runtime import Agent, Runtime
from core.store import Store
from core.tools import Tool, object_schema
from mediplan import continue_graph, graph_config
from test_runtime import ScriptedModel, call, finish, reply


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
        pages = [reply(call("read_artifact", {"key": "schedule", "revision": 1, "offset": offset, "limit": 200},
                            identifier=f"page_{offset}")) for offset in range(0, 700, 100)]
        model = ScriptedModel(*pages, finish())
        snapshot, events = self.run_graph(model, {"goal": "检查合成清单", "task_type": "conversation"})
        self.assertEqual(snapshot.values["status"], "completed")
        projected = [event for event in events if event["kind"] == "context_prepared"][-1]
        self.assertGreater(projected["context_previewed_receipts"], 0)
        self.assertEqual(projected["context_compacted_messages"], 0)
        self.assertLess(projected["context_bytes"], COMPACT_AT)
        sent = [decode(item["content"]) for item in model.requests[-1][0] if item["role"] == "tool"]
        original = [decode(item["content"]) for item in snapshot.values["messages"] if item["role"] == "tool"]
        self.assertEqual(sent[0]["artifacts"], [{"key": "schedule", "revision": 1}])
        self.assertEqual(sent[0]["next_offset"], original[0]["data"]["next_offset"])
        self.assertTrue(original[0]["data"]["items"])
        self.assertEqual(sent[-1]["data"], original[-2]["data"])

    def test_compaction_recovers_after_checkpoint_resume_and_preserves_real_evidence(self):
        self.store.seed({"schedule": ["制图条件"]})
        model = ScriptedModel(reply(call("read_state", {"keys": ["schedule"]}, identifier="initial_read")),
                              *(reply(call("inspect", {}, identifier=f"inspect_{i}")) for i in range(5)),
                              finish("needs_input", "请确认流线要求。"))
        goal = "沿原有主入口组织流线，读取清单。"
        waiting, events = self.run_graph(model, {"goal": goal, "task_type": "read_state",
                                                 "task_scope": {"keys": ["schedule"]}})
        self.assertTrue(waiting.interrupts)
        self.assertGreater(len(encode(waiting.values["messages"]).encode()), CONTEXT_LIMIT)
        self.assertTrue(any(event.get("context_compacted_messages", 0) > 0 for event in events))

        answer = "确认保留原有主入口，禁止穿越候诊区。"
        resumed_model = ScriptedModel(finish(text="已读取第 1 版清单。"))
        resumed, events = self.run_graph(resumed_model, Command(resume=answer))
        self.assertEqual(resumed.values["status"], "completed")
        self.assertEqual(resumed.values["evidence"], waiting.values["evidence"])
        self.assertTrue(any(event.get("verified") for event in events if event["kind"] == "completion_checked"))
        request = resumed_model.requests[0][0]
        self.assertIn({"role": "user", "content": goal}, request)
        self.assertIn({"role": "user", "content": answer}, request)
        summary = next(decode(item["content"][len(HISTORY_LABEL):]) for item in request
                       if item.get("content", "").startswith(HISTORY_LABEL))
        initial_read = next(item for item in request if item.get("tool_call_id") == "initial_read")
        self.assertEqual(decode(initial_read["content"])["data"]["schedule"]["revision"], 1)
        self.assertTrue(summary["progress"])
        self.assertFalse(all(item.get("tool_call_id") in {m.get("tool_call_id") for m in request}
                             for item in waiting.values["messages"] if item["role"] == "tool"))
        self.assertEqual({item["tool_call_id"] for item in request if item["role"] == "tool"},
                         {tool["id"] for item in request for tool in item.get("tool_calls", ())})

    def test_final_guard_counts_required_user_text_and_tool_definitions(self):
        history = [{"role": "user", "content": "诊" * 15_000}] * 4
        tools = [{"type": "function", "function": {"name": "review", "description": "s" * 13_000}}]
        system = {"role": "system", "content": "Read confirmed conditions."}
        context = prepare_context(system, history, tools, task_start=0, read_keys=())
        self.assertEqual(context.messages, [system, *history])
        self.assertGreater(context.request_bytes, CONTEXT_LIMIT)

    def test_context_protection_pauses_before_transport_and_keeps_same_work(self):
        model = ScriptedModel()
        with patch("core.runtime.CONTEXT_LIMIT", 1):
            paused, _ = self.run_graph(model, {"goal": "Analyze the supplied scope.", "task_type": "conversation"})
        self.assertFalse(model.requests)
        self.assertEqual(paused.values["stop_reason"], "context_limit")
        self.assertTrue(paused.interrupts)
        ready, command = continue_graph(paused, None)
        self.assertTrue(ready)
        completed, _ = self.run_graph(ScriptedModel(finish()), command)
        self.assertEqual(completed.values["status"], "completed")
        self.assertEqual(completed.values["work_id"], paused.values["work_id"])

    def test_scope_prioritizes_older_relevant_exchanges_under_pressure(self):
        history = [{"role": "user", "content": "Read the requested schedule."}]
        for number, key in enumerate(("schedule", "backup", "backup", "backup", "backup", "backup")):
            call_id = f"read_{number}"
            history.extend([
                reply(call("read_artifact", {"key": key, "revision": 1}, identifier=call_id)) | {"content": "a" * 31_000},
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

    def test_working_notes_survive_step_pause_without_becoming_execution_evidence(self):
        self.store.seed({"schedule": ["R01"]})
        goal = "保留北侧入口。请读取空间清单。"
        model = ScriptedModel(
            reply(call("record_context", {"confirmed_requirements": ["改用西侧入口"]}, identifier="invalid_quote")),
            reply(call("record_context", {"confirmed_requirements": ["保留北侧入口。"], "pending": ["读取清单"]},
                       identifier="save_notes")),
            finish(),
        )
        paused, events = self.run_graph(model, {"goal": goal, "task_type": "read_state",
                                                "task_scope": {"keys": ["schedule"]}}, max_steps=3)
        self.assertTrue(paused.interrupts)
        self.assertEqual(paused.values["status"], "limit_reached")
        self.assertEqual(paused.values["evidence"], [])
        receipts = [event["receipt"] for event in events if event["kind"] == "tool_result"]
        self.assertEqual([item.get("error", {}).get("code") for item in receipts],
                         ["invalid_context_source", None, "completion_unverified"])

        followup = ScriptedModel(
            reply(call("read_state", {"keys": ["schedule"]}, identifier="actual_read")),
            reply(call("record_context", {"pending": [], "decisions": ["清单已核对，沿用北侧入口"]}, identifier="update_notes")),
            finish(),
        )
        resumed, _ = self.run_graph(followup, Command(resume=""))
        self.assertEqual(resumed.values["status"], "completed")
        restored = next(decode(item["content"][len(WORKING_LABEL):]) for item in followup.requests[0][0]
                        if item["content"].startswith(WORKING_LABEL))
        self.assertEqual(restored["pending"], ["读取清单"])
        self.assertEqual(restored["confirmed_requirements"][0]["message_number"], 1)
        self.assertEqual(resumed.values["working_context"]["pending"], [])
        self.assertEqual([item["tool"] for item in resumed.values["evidence"]], ["read_state"])

        next_task, _ = self.run_graph(ScriptedModel(finish()), {"goal": "继续讨论平面布局", "task_type": "conversation"})
        self.assertEqual(next_task.values["working_context"], {
            "confirmed_requirements": restored["confirmed_requirements"],
            "decisions": ["清单已核对，沿用北侧入口"],
        })
        self.config = graph_config(str(uuid4()))
        separate, _ = self.run_graph(ScriptedModel(finish()), {"goal": "另一个任务", "task_type": "conversation"})
        self.assertEqual(separate.values["working_context"], {})


if __name__ == "__main__":
    unittest.main()
