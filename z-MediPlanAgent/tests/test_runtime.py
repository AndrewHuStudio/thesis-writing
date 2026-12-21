import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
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
from agents.topology import TOPOLOGY
from core.model import ModelError, decode, encode, streamed_message
from core.observability import protected_output
from core.runtime import Agent, Artifact, Runtime
from core.store import StaleState, Store
from mediplan import continue_graph, graph_config, load_prompt, mediplan
from tools.area import area_tool


def call(name, args, identifier="call_1"):
    return {"id": identifier, "type": "function", "function": {"name": name, "arguments": encode(args)}}


def reply(*calls):
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def finish(status="completed", text="已完成核算。"):
    return reply(call("finish", {"status": status, "message": text}))


def area_goal(goal, task_type="area_delivery", schedules=("area_schedule",)):
    return {"goal": goal, "task_type": task_type, "task_scope": {"schedules": list(schedules)}}


def delegate(assignment, schedule="area_schedule"):
    return reply(call("delegate", {"agent": "analyst", "assignment": assignment,
                                   "task_scope": {"operation": "area", "schedules": [schedule]}}))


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
        self.memo = {"source": "area_schedule", "source_revision": 1, "net_m2": 25}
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
        prompts = Path(__file__).resolve().parents[1] / "prompts"
        protocol = (prompts / "runtime.md").read_text(encoding="utf-8-sig").strip()
        for role in (LEAD, ANALYST, TOPOLOGY):
            with self.subTest(role=role.name):
                prompt = load_prompt(role.prompt)
                instructions = (prompts / f"{role.prompt}.md").read_text(encoding="utf-8-sig").strip()
                self.assertEqual(prompt, f"{protocol}\n\n{instructions}")
                self.assertIn(f"\n# {role.name.title()} ", prompt)
        with patch("mediplan.Runtime", wraps=Runtime) as assemble:
            graph = mediplan(None, self.store)
        self.assertEqual(assemble.call_args.args[2], (LEAD, ANALYST, TOPOLOGY))
        nodes = graph.get_graph().nodes
        self.assertEqual({name for name in nodes if name.startswith("specialist_")},
                         {"specialist_analyst", "specialist_topology"})

    def test_delegate_requires_layout_and_topology_scope(self):
        model = ScriptedModel(
            *(reply(call("delegate", {"agent": role.name, "assignment": "尝试委派", "task_scope": {}}))
              for role in (TOPOLOGY, LAYOUT)),
            finish(text="Topology 和 Layout 需要明确范围。"),
        )
        task, events = self.run_graph(model, {"goal": "检查委派权限", "task_type": "conversation"})
        self.assertEqual([r["error"]["code"] for r in self.receipts(task)[:2]], ["invalid_input"] * 2)
        self.assertFalse(any(event["kind"] == "delegated" for _, event in events))
        self.assertEqual(task.values["status"], "completed")

    def test_allowlisted_specialist_requires_professional_capabilities(self):
        from agents.group_design import STANDARDS
        from tools.group_design import ARTIFACTS, tools
        coordinator = Agent("lead", "Coordinate", "lead", delegates=("layout",))
        cases = (
            (replace(LAYOUT, tools=()), "professional tools"),
            (replace(LAYOUT, tools=("check_area",)), "validated artifact output"),
            (replace(LAYOUT, delegated_task_type=None), "professional completion standard"),
            (replace(LAYOUT, delegated_task_type="conversation"), "professional completion standard"),
        )
        for role, missing in cases:
            with self.subTest(role=role):
                with self.assertRaisesRegex(ValueError, f"Cannot delegate to layout: .*{missing}"):
                    Runtime(None, self.store, (coordinator, role), (*tools(self.store), area_tool(self.store)),
                            load_prompt=load_prompt, artifacts=ARTIFACTS, completion_standards=STANDARDS)

    def test_ready_specialist_still_requires_explicit_delegation_permission(self):
        from agents.group_design import STANDARDS
        from tools.group_design import ARTIFACTS, tools
        coordinator = Agent("lead", "Coordinate", "lead")
        runtime = Runtime(None, self.store, (coordinator, LAYOUT), tools(self.store),
                          load_prompt=load_prompt, artifacts=ARTIFACTS, completion_standards=STANDARDS)
        self.assertEqual(runtime.agents["layout"], LAYOUT)
        self.assertNotIn("specialist_layout", runtime.graph("lead").get_graph().nodes)

    def test_langgraph_subgraph_visible_in_events_and_restricted(self):
        model = ScriptedModel(
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1})),
            delegate("核对主清单"),
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1})),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": "unauthorized"})),
            finish(text="主清单第 1 版合计 25 m²"),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": self.memo})),
            finish(),
        )
        snapshot, events = self.run_graph(model, area_goal("委派独立复核并保存"))
        self.assertEqual(snapshot.values["status"], "completed")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (1, self.memo))
        analyst = [(namespace, e) for namespace, e in events if e["agent"] == "analyst"]
        self.assertTrue(analyst[0][0])
        self.assertEqual(analyst[0][1]["parent_task_id"], self.config["configurable"]["thread_id"])
        self.assertNotIn("check_area", model.requests[0][1])
        self.assertIn("check_area", model.requests[2][1])
        self.assertNotIn("delegate", model.requests[2][1])
        self.assertNotIn("write_state", model.requests[2][1])
        receipts = [e["receipt"] for _, e in analyst if e["kind"] == "tool_result"]
        self.assertEqual(receipts[0]["data"]["net_m2"], 25)
        self.assertEqual(receipts[1]["error"]["code"], "permission_denied")
        lead_receipts = self.receipts(snapshot)
        self.assertEqual(lead_receipts[0]["error"]["code"], "permission_denied")
        self.assertEqual(lead_receipts[1]["data"]["agent"], "analyst")
        self.assertEqual(lead_receipts[1]["data"]["task_id"], analyst[0][1]["task_id"])

    def test_area_spans_report_child_identity_under_a_lead_trace(self):
        thread = self.config["configurable"]["thread_id"]
        model = ScriptedModel(
            delegate("核对主清单"),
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
            graph.invoke(area_goal("委派核算", "area_analysis"), self.config)
        runs = [upload.args[0] for upload in uploads.call_args_list]
        delegated = next(run for run in runs if run.name == "delegate")
        audit = next(run for run in runs if run.name == "check_area")
        self.assertEqual(delegated.metadata["agent"], "lead")
        self.assertEqual(delegated.metadata["task_id"], thread)
        self.assertEqual(audit.metadata["agent"], "analyst")
        self.assertEqual(audit.metadata["parent_task_id"], thread)
        self.assertEqual(audit.metadata["thread_id"], thread)
        self.assertNotEqual(audit.metadata["task_id"], thread)
        models = [run for run in runs if run.run_type == "llm"]
        self.assertEqual([run.metadata["agent"] for run in models], ["lead", "analyst", "analyst", "lead"])
        gates = [run for run in runs if run.name == "validate_completion"]
        self.assertEqual([run.metadata["agent"] for run in gates], ["analyst", "lead"])
        self.assertTrue(all(run.outputs["verified"] for run in gates))

    def test_input_pause_resumes_using_new_saver_and_prior_evidence(self):
        model = ScriptedModel(
            reply(call("write_state", {"key": "area_schedule", "expected_revision": 1, "value": []})),
            delegate("核对备选清单", "area_alternative"),
            reply(call("check_area", {"schedule": "area_alternative", "expected_revision": 1})),
            finish("needs_input", "备选清单缺少 R1 的处数，净面积未核实。"),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 5, "value": self.memo})),
            finish("needs_input", "请提供 R1 的处数。"),
        )
        paused, events = self.run_graph(model, area_goal("核算备选清单", "area_analysis", ("area_alternative",)))
        self.assertEqual(paused.interrupts[0].value["question"], "请提供 R1 的处数。")
        receipts = self.receipts(paused)
        self.assertEqual(receipts[0]["error"]["code"], "permission_denied")
        audit = next(event["receipt"]["data"] for _, event in events
                     if event["kind"] == "tool_result" and event["agent"] == "analyst"
                     and event["receipt"]["tool"] == "check_area")
        self.assertEqual(audit["missing_ids"], ["R1"])
        self.assertIsNone(audit["net_m2"])
        self.assertEqual(receipts[1]["data"]["status"], "needs_input")
        self.assertEqual(receipts[2]["error"]["code"], "permission_denied")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))
        model = ScriptedModel(delegate("核对已补件的备选清单", "area_alternative"),
                              reply(call("check_area", {"schedule": "area_alternative", "expected_revision": 2})),
                              finish(), finish())
        self.store.commit("supplement", key="area_alternative", expected_revision=1, value=[self.room])
        resumed, _ = self.run_graph(model, Command(resume="已补 2 处"))
        self.assertEqual(resumed.values["status"], "completed")
        self.assertEqual(resumed.values["completion_result"]["totals"][0]["source_revision"], 2)
        self.assertEqual(model.requests[0][0][-1]["content"], "已补 2 处")
        self.assertIn("请提供 R1 的处数。", encode(model.requests[0][0]))

    def test_graph_retry_after_process_failure_reuses_committed_receipt(self):
        write = reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": self.memo}))
        with self.assertRaisesRegex(RuntimeError, "crash"):
            self.run_graph(ScriptedModel(write, RuntimeError("crash")), area_goal("保存成果"))
        model = ScriptedModel(finish())
        task, _ = self.run_graph(model, None)
        self.assertTrue(decode(model.requests[0][0][-1]["content"])["ok"])
        self.assertEqual(task.values["status"], "completed")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (1, self.memo))

    def test_transport_retry_then_native_pause_after_provisional_text(self):
        def disconnect(publish):
            publish("partial")
            raise ModelError("Interrupted", retryable=True)

        task, events = self.run_graph(ScriptedModel(ModelError("timeout", retryable=True), disconnect),
                                      {"goal": "测试断线", "task_type": "conversation"})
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

    def test_unexecuted_delivery_cannot_finish_completed(self):
        model = ScriptedModel(finish(), finish("blocked", "尚缺实际成果"))
        task, _ = self.run_graph(model, area_goal("核算主清单并保存备忘"))
        first = self.receipts(task)[0]
        self.assertFalse(first["ok"], first)
        self.assertEqual(first["error"]["code"], "completion_unverified")
        self.assertEqual(task.values["status"], "blocked")

    def test_conversation_can_finish_without_writes_and_does_not_classify_followup(self):
        chat, _ = self.run_graph(ScriptedModel(finish(text="净面积按空间逐项相加。")),
                                 {"goal": "什么是净面积？", "task_type": "conversation"})
        self.assertEqual(chat.values["status"], "completed")
        followup, _ = self.run_graph(ScriptedModel(finish(), finish("needs_input", "请声明新任务类型。")),
                                     {"goal": "请实际核算主清单并保存"})
        self.assertEqual(self.receipts(followup)[-2]["error"]["code"], "completion_unverified")
        self.assertIsNone(followup.values["completion_type"])
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))

    def test_read_only_completion_requires_all_requested_current_reads(self):
        model = ScriptedModel(reply(call("read_state", {"keys": ["area_schedule"]})), finish(),
                              reply(call("read_state", {"keys": ["area_memo"]})), finish())
        task, _ = self.run_graph(model, {"goal": "查询主清单和现有备忘", "task_type": "read_state",
                                        "task_scope": {"keys": ["area_schedule", "area_memo"]}})
        _, rejected, _, accepted = self.receipts(task)
        self.assertIn("area_memo (revision 0)", rejected["error"]["message"])
        self.assertTrue(accepted["ok"])
        self.assertEqual(task.values["status"], "completed")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))

    def test_caller_can_classify_an_unclassified_task_at_resume(self):
        paused, _ = self.run_graph(ScriptedModel(finish("needs_input", "请指定任务类型。")),
                                   {"goal": "查看主清单"})
        ready, command = continue_graph(paused, "只读查询", {
            "task_type": "read_state", "task_scope": {"keys": ["area_schedule"]},
        })
        self.assertTrue(ready)
        model = ScriptedModel(reply(call("read_state", {"keys": ["area_schedule"]})), finish())
        completed, _ = self.run_graph(model, command)
        self.assertEqual(completed.values["status"], "completed")
        self.assertEqual(completed.values["completion_type"], "read_state")
        self.assertEqual(completed.values["completion_scope"], {"keys": ["area_schedule"]})

    def test_area_completion_requires_scoped_evidence_and_can_report_adverse_findings(self):
        self.store.commit("duplicate", key="area_schedule", expected_revision=1, value=[self.room, self.room])
        model = ScriptedModel(
            delegate("计算主清单"),
            finish(),  # Analyst cannot complete without a real check.
            reply(call("check_area", {"schedule": "area_alternative", "expected_revision": 1})),
            finish(),  # A real result from a different schedule is insufficient.
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1})),
            finish(),  # A stale attempt is insufficient too.
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 2})),
            finish(text="计算已完成，主清单有重复编号。"),
            finish(text="计算已完成，主清单有重复编号。"),
        )
        task, events = self.run_graph(model, area_goal("计算主清单", "area_analysis"))
        checks = [(e["agent"], e["verified"]) for _, e in events if e["kind"] == "completion_checked"]
        self.assertEqual(checks, [("analyst", False)] * 3 + [("analyst", True), ("lead", True)])
        for index in (2, 4, 6):
            self.assertIn("area_schedule (revision 2)", decode(model.requests[index][0][-1]["content"])["error"]["message"])
        self.assertEqual(task.values["status"], "completed")
        calculation = task.values["completion_result"]["totals"][0]
        self.assertEqual((calculation["status"], calculation["error"]["code"], calculation["source_revision"]),
                         ("issues_found", "duplicate_space", 2))
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))

    def test_saved_area_result_for_other_scope_cannot_complete(self):
        model = ScriptedModel(reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": self.memo})),
                              finish(), finish("blocked", "当前备忘的来源不在任务范围内。"))
        task, _ = self.run_graph(model, area_goal("从备选清单保存面积", schedules=("area_alternative",)))
        saved, rejected, _ = self.receipts(task)
        self.assertTrue(saved["ok"])
        self.assertIn("outside the task scope", rejected["error"]["message"])
        self.assertEqual(task.values["status"], "blocked")

    def test_saved_area_result_must_still_reference_current_source(self):
        def change_source(_):
            self.store.commit("new-schedule", key="area_schedule", expected_revision=1, value=[])
            return finish()

        model = ScriptedModel(reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": self.memo})),
                              change_source, finish("blocked", "来源已更新，需重新核算。"))
        task, _ = self.run_graph(model, area_goal("保存当前版本面积"))
        saved, rejected, _ = self.receipts(task)
        self.assertTrue(saved["ok"])
        self.assertIn("current revision is 2", rejected["error"]["message"])
        self.assertEqual(task.values["status"], "blocked")

    def test_followup_delivery_cannot_claim_an_earlier_tasks_write(self):
        write = reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": self.memo}))
        saved, _ = self.run_graph(ScriptedModel(write, finish()), area_goal("保存当前版本面积"))
        self.assertEqual(saved.values["status"], "completed")
        followup, _ = self.run_graph(ScriptedModel(finish(), finish("blocked", "本轮尚未写入。")),
                                     area_goal("按新任务保存面积"))
        rejected = self.receipts(followup)[-2]
        self.assertIn("in this task", rejected["error"]["message"])
        self.assertEqual(followup.values["status"], "blocked")

    def test_invalid_area_memo_is_rejected_and_model_can_correct_it(self):
        rejected_values = (
            ("25 m²", "area_memo failed schema"),
            (25, "area_memo failed schema"),
            ({"net_m2": 25}, "required fields"),
            (self.memo | {"net_m2": -1}, "area_memo.net_m2"),
            (self.memo | {"net_m2": 24}, "verified total 25"),
            (self.memo | {"source_revision": 2}, "current revision is 1"),
            (self.memo | {"source": "area_alternative"}, "complete source schedule"),
        )
        model = ScriptedModel(
            *(reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": value}))
              for value, _ in rejected_values),
            reply(call("read_state", {"keys": ["area_memo"]})),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 0,
                                      "value": self.memo | {"evidence": "Analyst 已核对主清单"}})),
            reply(call("write_state", {"key": "area_memo", "expected_revision": 1,
                                      "value": self.memo | {"net_m2": 26}})),
            finish(),
        )
        task, _ = self.run_graph(model, area_goal("保存主清单第 1 版的已核实净面积"))
        *rejections, read, saved, rejected_update, _ = self.receipts(task)
        self.assertEqual(len(rejections), len(rejected_values))
        for index, (rejected, (_, detail)) in enumerate(zip(rejections, rejected_values), start=1):
            self.assertEqual(decode(model.requests[index][0][-1]["content"]), rejected)
            self.assertFalse(rejected["ok"], rejected)
            self.assertEqual(rejected["error"]["code"], "invalid_artifact")
            self.assertIn(detail, rejected["error"]["message"])
        self.assertEqual(read["data"]["area_memo"], {"revision": 0, "value": None})
        self.assertEqual(saved["data"]["revision"], 1)
        self.assertEqual(rejected_update["error"]["code"], "invalid_artifact")
        self.assertEqual(self.store.read(["area_memo"])["area_memo"],
                         (1, self.memo | {"evidence": "Analyst 已核对主清单"}))

    def test_state_write_is_idempotent_and_stale_write_rolls_back(self):
        args = {"key": "area_memo", "expected_revision": 0, "value": "legacy memo"}
        legacy = self.store.commit("op", **args)
        with patch.object(Runtime, "operation_id", return_value="op"):
            task, _ = self.run_graph(ScriptedModel(reply(call("write_state", args)), finish()),
                                     {"goal": "恢复已提交的历史写操作", "task_type": "conversation"})
        self.assertEqual(self.receipts(task)[0]["data"], legacy)
        with self.assertRaisesRegex(ValueError, "different arguments"):
            self.store.commit("op", **(args | {"value": self.memo}))
        with self.assertRaises(StaleState):
            self.store.commit("other-op", **args)
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (1, "legacy memo"))
        with self.assertRaises(StaleState):
            self.store.seed({"project": "example", "area_schedule": []})
        self.assertEqual(self.store.read(["project"])["project"], (0, None))

    def test_generic_artifact_registry_uses_the_schema_for_the_selected_key(self):
        agent = Agent("author", "Write project artifacts", "lead", read_keys=("table", "note"),
                      write_keys=("table", "note"))
        with self.assertRaisesRegex(ValueError, "No artifact schema registered"):
            Runtime(None, self.store, (agent,), load_prompt=load_prompt)
        artifacts = {"table": Artifact({"type": "array"}), "note": Artifact({"type": "string"})}
        model = ScriptedModel(
            reply(call("write_state", {"key": "table", "expected_revision": 0, "value": "valid only for note"})),
            reply(call("write_state", {"key": "table", "expected_revision": 0, "value": []})),
            finish(),
        )
        runtime = Runtime(model, self.store, (agent,), load_prompt=load_prompt, artifacts=artifacts)
        schema = runtime.registry(agent, True)["write_state"].definition()["function"]["parameters"]
        self.assertEqual(schema["properties"]["value"]["anyOf"],
                         [{"type": "array", "title": "table"}, {"type": "string", "title": "note"}])
        with tracing_context(enabled=False):
            task = runtime.graph(agent.name).invoke({"goal": "Save table", "task_type": "conversation"})
        receipts = [decode(m["content"]) for m in task["messages"] if m["role"] == "tool"]
        self.assertEqual(receipts[0]["error"]["code"], "invalid_artifact")
        self.assertTrue(receipts[1]["ok"])
        self.assertEqual(self.store.read(["table", "note"]), {"table": (1, []), "note": (0, None)})

    def test_rejects_future_schema_version(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("PRAGMA user_version = 4")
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
