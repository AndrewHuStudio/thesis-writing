import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langsmith import Client, trace, tracing_context
from langsmith.run_trees import RunTree

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from core.model import ModelError, decode, encode, streamed_message
from core.observability import protected_output
from core.store import StaleState, Store
from mediplan import graph_config, load_prompt, mediplan


def call(name, args, identifier="call_1"):
    return {"id": identifier, "type": "function", "function": {"name": name, "arguments": encode(args)}}


def reply(*calls):
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def finish(status="completed", text="已完成核算。"):
    return reply(call("finish", {"status": status, "message": text}))


class ScriptedModel:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def complete(self, messages, tools, publish):
        self.requests.append((messages, {tool["function"]["name"] for tool in tools}))
        value = next(self.responses)
        if isinstance(value, Exception):
            raise value
        if callable(value):
            return value(publish)
        return value


class GraphTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "project.sqlite3"
        self.store = Store(self.path)
        self.room = {"id": "R1", "count": 2, "target_net_m2": 12.5}
        self.store.seed({"area_schedule": [self.room], "area_alternative": [{**self.room, "count": None}]})
        self.config = graph_config(str(uuid4()))

    def run_graph(self, model, graph_input, **limits):
        with SqliteSaver.from_conn_string(str(self.path)) as saver, tracing_context(enabled=False):
            graph = mediplan(model, Store(self.path), checkpointer=saver, retry_delay=0, **limits)
            events = list(graph.stream(graph_input, self.config, stream_mode="custom", subgraphs=True,
                                       durability="sync", version="v1"))
            return graph.get_state(self.config), events

    @staticmethod
    def receipts(snapshot):
        return [decode(m["content"]) for m in snapshot.values["messages"] if m["role"] == "tool"]

    def test_assembly_loads_role_prompts_and_exposes_only_ready_specialists(self):
        for role in (LEAD, ANALYST, TOPOLOGY, LAYOUT, REVIEWER):
            with self.subTest(role=role.name):
                prompt = load_prompt(role.prompt)
                self.assertTrue(prompt.startswith("# 运行协议"))
                self.assertIn(f"\n# {role.name.title()} ", prompt)
        graph = mediplan(None, self.store)
        nodes = graph.get_graph().nodes
        self.assertEqual({name for name in nodes if name.startswith("specialist_")}, {"specialist_reviewer"})

    def test_langgraph_subgraph_visible_in_events_and_restricted(self):
        model = ScriptedModel(
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1})),
            reply(call("delegate", {"agent": "reviewer", "assignment": "核对主清单"})),
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1})),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": "unauthorized"})),
            finish(text="主清单第 1 版合计 25 m²"),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": {"net_m2": 25}})),
            finish(),
        )
        snapshot, events = self.run_graph(model, {"goal": "委派独立复核并保存"})
        self.assertEqual(snapshot.values["status"], "completed")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (1, {"net_m2": 25}))
        reviewer = [(namespace, e) for namespace, e in events if e["agent"] == "reviewer"]
        self.assertTrue(reviewer[0][0])
        self.assertEqual(reviewer[0][1]["parent_task_id"], self.config["configurable"]["thread_id"])
        self.assertNotIn("check_area", model.requests[0][1])
        self.assertIn("check_area", model.requests[2][1])
        self.assertNotIn("delegate", model.requests[2][1])
        self.assertNotIn("write_state", model.requests[2][1])
        receipts = [e["receipt"] for _, e in reviewer if e["kind"] == "tool_result"]
        self.assertEqual(receipts[0]["data"]["net_m2"], 25)
        self.assertEqual(receipts[1]["error"]["code"], "permission_denied")
        lead_receipts = self.receipts(snapshot)
        self.assertEqual(lead_receipts[0]["error"]["code"], "permission_denied")
        self.assertEqual(lead_receipts[1]["data"]["agent"], "reviewer")
        self.assertEqual(lead_receipts[1]["data"]["task_id"], reviewer[0][1]["task_id"])

    def test_review_spans_report_child_identity_under_a_lead_trace(self):
        thread = self.config["configurable"]["thread_id"]
        model = ScriptedModel(
            reply(call("delegate", {"agent": "reviewer", "assignment": "核对主清单"})),
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1})),
            finish(text="主清单合计 25 m²"),
            finish(),
        )
        client = Client(api_url="http://127.0.0.1:9", auto_batch_tracing=False)
        with patch.object(Client, "create_run"), patch.object(Client, "update_run"), \
                patch.object(RunTree, "post"), patch.object(RunTree, "patch", autospec=True) as uploads, \
                tracing_context(enabled=True, client=client), \
                trace("test lead", metadata={"agent": "lead", "task_id": thread, "thread_id": thread}):
            graph = mediplan(model, self.store)
            graph.invoke({"goal": "委派核算"}, self.config)
        runs = [upload.args[0] for upload in uploads.call_args_list]
        delegated = next(run for run in runs if run.name == "delegate")
        audit = next(run for run in runs if run.name == "check_area")
        self.assertEqual(delegated.metadata["agent"], "lead")
        self.assertEqual(delegated.metadata["task_id"], thread)
        self.assertEqual(audit.metadata["agent"], "reviewer")
        self.assertEqual(audit.metadata["parent_task_id"], thread)
        self.assertEqual(audit.metadata["thread_id"], thread)
        self.assertNotEqual(audit.metadata["task_id"], thread)
        models = [run for run in runs if run.run_type == "llm"]
        self.assertEqual([run.metadata["agent"] for run in models], ["lead", "reviewer", "reviewer", "lead"])

    def test_input_pause_resumes_using_new_saver_and_prior_evidence(self):
        model = ScriptedModel(
            reply(call("write_state", {"key": "area_schedule", "expected_revision": 1, "value": []})),
            reply(call("delegate", {"agent": "reviewer", "assignment": "核对备选清单"})),
            reply(call("check_area", {"schedule": "area_alternative", "expected_revision": 1})),
            finish("needs_input", "备选清单缺少 R1 的处数，净面积未核实。"),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 5, "value": 123})),
            finish("needs_input", "请提供 R1 的处数。"),
        )
        paused, events = self.run_graph(model, {"goal": "核算备选清单"})
        self.assertEqual(paused.interrupts[0].value["question"], "请提供 R1 的处数。")
        receipts = self.receipts(paused)
        self.assertEqual(receipts[0]["error"]["code"], "invalid_input")
        audit = next(event["receipt"]["data"] for _, event in events
                     if event["kind"] == "tool_result" and event["agent"] == "reviewer"
                     and event["receipt"]["tool"] == "check_area")
        self.assertEqual(audit["missing_ids"], ["R1"])
        self.assertIsNone(audit["net_m2"])
        self.assertEqual(receipts[1]["data"]["status"], "needs_input")
        self.assertEqual(receipts[2]["error"]["code"], "stale_revision")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))
        model = ScriptedModel(finish())
        resumed, _ = self.run_graph(model, Command(resume="已补 2 处"))
        self.assertEqual(resumed.values["status"], "completed")
        self.assertEqual(model.requests[0][0][-1]["content"], "已补 2 处")
        self.assertIn("请提供 R1 的处数。", encode(model.requests[0][0]))

    def test_graph_retry_after_process_failure_reuses_committed_receipt(self):
        write = reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": "save once"}))
        with self.assertRaisesRegex(RuntimeError, "crash"):
            self.run_graph(ScriptedModel(write, RuntimeError("crash")), {"goal": "保存成果"})
        model = ScriptedModel(finish())
        task, _ = self.run_graph(model, None)
        self.assertTrue(decode(model.requests[0][0][-1]["content"])["ok"])
        self.assertEqual(task.values["status"], "completed")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (1, "save once"))

    def test_transport_retry_then_native_pause_after_provisional_text(self):
        def disconnect(publish):
            publish("partial")
            raise ModelError("Interrupted", retryable=True)

        task, events = self.run_graph(ScriptedModel(ModelError("timeout", retryable=True), disconnect),
                                      {"goal": "测试断线"})
        self.assertEqual(task.values["status"], "failed")
        self.assertEqual(task.values["messages"], [{"role": "user", "content": "测试断线"}])
        self.assertEqual([e["retrying"] for _, e in events if e["kind"] == "model_failed"], [True, False])
        completed, _ = self.run_graph(ScriptedModel(finish()), Command(resume=""))
        self.assertEqual(completed.values["status"], "completed")

    def test_batch_and_step_limit(self):
        replies = reply(call("finish", {"status": "blocked", "message": "unverified"}),
                        call("read_state", {"keys": ["area_schedule"]}, "call_2"))
        task, _ = self.run_graph(ScriptedModel(replies), {"goal": "验证结束状态"}, max_steps=1)
        self.assertEqual(task.values["status"], "limit_reached")
        self.assertEqual([r["error"]["code"] for r in self.receipts(task)], ["invalid_batch", "invalid_batch"])

    def test_state_write_is_idempotent_and_stale_write_rolls_back(self):
        args = {"key": "area_memo", "expected_revision": 0, "value": 25}
        self.assertEqual(self.store.commit("op", **args), self.store.commit("op", **args))
        with self.assertRaisesRegex(ValueError, "different arguments"):
            self.store.commit("op", **(args | {"value": 26}))
        with self.assertRaises(StaleState):
            self.store.commit("other-op", **args)
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (1, 25))
        with self.assertRaises(StaleState):
            self.store.seed({"project": "example", "area_schedule": []})
        self.assertEqual(self.store.read(["project"])["project"], (0, None))

    def test_rejects_future_schema_version(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("PRAGMA user_version = 3")
        with self.assertRaisesRegex(ValueError, "Unsupported project database schema"):
            Store(self.path)


class StreamingTests(unittest.TestCase):
    def test_reassembles_api_fragments_deduplicates_call_id_and_reads_usage(self):
        def packet(delta, finish=None):
            return "data: " + encode({"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"

        raw = packet({"content": "核对", "reasoning_content": "private"})
        raw += packet({"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                       "function": {"name": "read_", "arguments": '{"key'}}]})
        raw += packet({"tool_calls": [{"index": 0, "id": "c1",
                                       "function": {"name": "state", "arguments": '":[]}'}}]})
        raw += packet({}, "tool_calls") + 'data: {"choices":[],"usage":{"prompt_tokens":12}}\n\ndata: [DONE]\n\n'
        chunks = []
        result = streamed_message(io.BytesIO(raw.encode()), chunks.append)
        self.assertEqual(result["tool_calls"], [call("read_state", {"key": []}, "c1")])
        self.assertEqual(result["usage"], {"prompt_tokens": 12})
        self.assertEqual(chunks, ["核对"])

    def test_rejects_stream_without_a_finish_reason(self):
        raw = b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n'
        with self.assertRaisesRegex(ModelError, "complete response"):
            streamed_message(io.BytesIO(raw), lambda text: None)

    def test_protected_trace_keeps_usage_only(self):
        self.assertEqual(protected_output({"message": "project content", "usage_metadata": {"total_tokens": 4}}),
                         {"usage_metadata": {"total_tokens": 4}})
