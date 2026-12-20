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
from agents.area_completion import AREA_REVIEW
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.review_completion import REVIEW
from tools.reviewer.recheck import comparison_tool
from tools.reviewer.publication import REPORT, REPORT_KEY, REVIEW_FLOOR, issue_tool
from agents.topology import TOPOLOGY
from core.model import ModelError, decode, encode, streamed_message
from core.observability import protected_output
from core.runtime import Agent, Artifact, Runtime
from core.store import StaleState, Store
from mediplan import continue_graph, graph_config, load_prompt, mediplan
from tools.area import area_tool
from tools.area_report import AREA_REPORT, AREA_REPORT_KEY, PUBLISH_AREA_REVIEW


def call(name, args, identifier="call_1"):
    return {"id": identifier, "type": "function", "function": {"name": name, "arguments": encode(args)}}


def reply(*calls):
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def finish(status="completed", text="已完成核算。"):
    return reply(call("finish", {"status": status, "message": text}))


def area_goal(goal, task_type="area_delivery", schedules=("area_schedule",)):
    return {"goal": goal, "task_type": task_type, "task_scope": {"schedules": list(schedules)}}


def delegate(assignment, schedule="area_schedule"):
    return reply(call("delegate", {"agent": "reviewer", "assignment": assignment,
                                   "task_scope": {"schedules": [schedule]}}))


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
        for role in (LEAD, ANALYST, TOPOLOGY, LAYOUT, REVIEWER):
            with self.subTest(role=role.name):
                prompt = load_prompt(role.prompt)
                instructions = (prompts / f"{role.prompt}.md").read_text(encoding="utf-8-sig").strip()
                self.assertEqual(prompt, f"{protocol}\n\n{instructions}")
                self.assertIn(f"\n# {role.name.title()} ", prompt)
        with patch("mediplan.Runtime", wraps=Runtime) as assemble:
            graph = mediplan(None, self.store)
        self.assertEqual(assemble.call_args.args[2], (LEAD, ANALYST, TOPOLOGY, LAYOUT, REVIEWER))
        nodes = graph.get_graph().nodes
        self.assertEqual({name for name in nodes if name.startswith("specialist_")},
                         {"specialist_reviewer", "specialist_analyst", "specialist_topology", "specialist_layout"})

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
        coordinator = Agent("lead", "Coordinate", "lead", delegates=("reviewer",))
        cases = (
            (replace(REVIEWER, tools=()), "professional tools"),
            (replace(REVIEWER, tools=("check_area",)), "validated artifact output"),
            (replace(REVIEWER, delegated_task_type=None), "professional completion standard"),
            (replace(REVIEWER, delegated_task_type="conversation"), "professional completion standard"),
        )
        for role, missing in cases:
            with self.subTest(role=role):
                with self.assertRaisesRegex(ValueError, f"Cannot delegate to reviewer: .*{missing}"):
                    Runtime(None, self.store, (coordinator, role),
                            (area_tool(self.store), PUBLISH_AREA_REVIEW, REVIEW_FLOOR, issue_tool(self.store),
                             comparison_tool(self.store)),
                            load_prompt=load_prompt, artifacts={AREA_REPORT_KEY: AREA_REPORT, REPORT_KEY: REPORT},
                            completion_standards={"review": REVIEW})

    def test_ready_specialist_still_requires_explicit_delegation_permission(self):
        coordinator = Agent("lead", "Coordinate", "lead")
        runtime = Runtime(None, self.store, (coordinator, REVIEWER),
                          (area_tool(self.store), PUBLISH_AREA_REVIEW, REVIEW_FLOOR, issue_tool(self.store),
                           comparison_tool(self.store)),
                          load_prompt=load_prompt, artifacts={AREA_REPORT_KEY: AREA_REPORT, REPORT_KEY: REPORT},
                          completion_standards={"review": REVIEW})
        self.assertEqual(runtime.agents["reviewer"], REVIEWER)
        self.assertNotIn("delegate", runtime.registry(coordinator, allow_delegation=True))
        self.assertNotIn("specialist_reviewer", runtime.graph("lead").get_graph().nodes)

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
            graph.invoke(area_goal("委派核算", "area_review"), self.config)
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
        gates = [run for run in runs if run.name == "validate_completion"]
        self.assertEqual([run.metadata["agent"] for run in gates], ["reviewer", "lead"])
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
        paused, events = self.run_graph(model, area_goal("核算备选清单", "area_review", ("area_alternative",)))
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
        model = ScriptedModel(delegate("核对已补件的备选清单", "area_alternative"),
                              reply(call("check_area", {"schedule": "area_alternative", "expected_revision": 2})),
                              finish(), finish())
        self.store.commit("supplement", key="area_alternative", expected_revision=1, value=[self.room])
        resumed, _ = self.run_graph(model, Command(resume="已补 2 处"))
        self.assertEqual(resumed.values["status"], "completed")
        self.assertEqual(resumed.values["completion_result"]["reviews"][0]["source_revision"], 2)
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

    def test_review_completion_requires_scoped_evidence_and_can_report_adverse_findings(self):
        self.store.commit("duplicate", key="area_schedule", expected_revision=1, value=[self.room, self.room])
        model = ScriptedModel(
            delegate("审查主清单"),
            finish(),  # Reviewer cannot complete without a real check.
            reply(call("check_area", {"schedule": "area_alternative", "expected_revision": 1})),
            finish(),  # A real result from a different schedule is insufficient.
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 1})),
            finish(),  # A stale attempt is insufficient too.
            reply(call("check_area", {"schedule": "area_schedule", "expected_revision": 2})),
            finish(text="审查已完成，主清单有重复编号。"),
            finish(text="审查已完成，主清单有重复编号。"),
        )
        task, events = self.run_graph(model, area_goal("审查主清单", "area_review"))
        checks = [(e["agent"], e["verified"]) for _, e in events if e["kind"] == "completion_checked"]
        self.assertEqual(checks, [("reviewer", False)] * 3 + [("reviewer", True), ("lead", True)])
        for index in (2, 4, 6):
            self.assertIn("area_schedule (revision 2)", decode(model.requests[index][0][-1]["content"])["error"]["message"])
        self.assertEqual(task.values["status"], "completed")
        lead_review = task.values["completion_result"]["reviews"][0]
        self.assertEqual((lead_review["status"], lead_review["error"]["code"], lead_review["source_revision"]),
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

    def test_large_published_report_handoff_contains_only_reference_and_summary(self):
        key = "area_review_report"
        missing_ids = [f"{index:04d}" + "诊" * 60 for index in range(900)]
        rooms = [{"id": identifier, "count": None, "target_net_m2": 20} for identifier in missing_ids]
        self.store.commit("large-schedule", key="area_alternative", expected_revision=1, value=rooms)
        reference = {"key": key, "revision": 1}
        select = reference | {"path": ["reviews", 0, "missing_ids"], "limit": 2}
        model = ScriptedModel(
            delegate("发布完整报告，交接引用", "area_alternative"),
            reply(call("publish_area_review", {"sources": {"area_alternative": 2}, "expected_revision": 0})),
            finish(text="备选清单第 2 版缺少处数，已发布报告。"),
            reply(call("read_state", {"keys": [key, "area_alternative"]})),
            reply(call("read_artifact", reference | {"path": ["reviews"]})),
            reply(call("read_artifact", select)),
            reply(call("read_artifact", select | {"offset": 2})),
            reply(call("read_artifact", select | {"limit": 2000})),
            finish(text="核对报告引用和缺项明细。"),
        )
        task, events = self.run_graph(model, area_goal("发布并核对备选面积报告", "area_review", ("area_alternative",)))
        self.assertEqual(task.values["status"], "completed")
        handoff, lookup, root, first, second, broad_page, _ = self.receipts(task)
        self.assertEqual(handoff["data"]["artifacts"], [reference])
        self.assertNotIn("completion", handoff["data"])
        self.assertNotIn(missing_ids[0], encode(handoff))
        self.assertEqual(lookup["data"][key], {"revision": 1, "artifact": reference})
        self.assertEqual(lookup["data"]["area_alternative"]["revision"], 2)
        self.assertNotIn("value", lookup["data"]["area_alternative"])
        self.assertEqual(root["data"]["items"], [{"index": 0, "expand": True}])
        self.assertEqual(first["data"]["next_offset"], 2)
        self.assertEqual([item["value"] for item in first["data"]["items"] + second["data"]["items"]], missing_ids[:4])
        self.assertLessEqual(len(encode(broad_page["data"]).encode()), 24_000)
        self.assertLess(broad_page["data"]["next_offset"], len(missing_ids))
        publication = next(e["receipt"] for _, e in events
                           if e["kind"] == "tool_result" and e["receipt"]["tool"] == "publish_area_review")
        self.assertEqual(publication["data"], reference)
        self.assertEqual(task.values["completion_result"]["reviews"][0]["missing_count"], len(missing_ids))
        stored = self.store.read([key])[key][1]
        self.assertGreater(len(encode(stored).encode()), 48_000)
        self.assertEqual(stored["reviews"][0]["missing_ids"], missing_ids)

        readonly = ScriptedModel(
            delegate("仅核算，不发布报告", "area_alternative"),
            reply(call("check_area", {"schedule": "area_alternative", "expected_revision": 2})),
            finish(text="备选清单缺少处数。"), finish(),
        )
        task, _ = self.run_graph(readonly, area_goal("只读审查备选清单", "area_review", ("area_alternative",)))
        self.assertEqual(task.values["status"], "completed")
        review = task.values["completion_result"]["reviews"][0]
        self.assertEqual(review["missing_count"], len(missing_ids))
        self.assertEqual(review["missing_ids_sample"], missing_ids[:5])
        self.assertEqual(self.store.read([key])[key][0], 1)

    def test_superseded_pages_and_ungranted_keys_are_rejected(self):
        self.store.commit("replacement", key="area_schedule", expected_revision=1, value=[self.room] * 3)
        self.store.seed({"private": ["undisclosed"]})
        model = ScriptedModel(
            reply(call("read_artifact", {"key": "area_schedule", "revision": 1, "offset": 1})),
            reply(call("read_artifact", {"key": "private", "revision": 1})),
            reply(call("read_artifact", {"key": "area_schedule", "revision": 2, "limit": 1.0})),
            finish(text="当前清单第 2 版。"),
        )
        task, _ = self.run_graph(model, {"goal": "查看清单版本", "task_type": "conversation"})
        stale, unauthorized, current, _ = self.receipts(task)
        self.assertEqual(stale["error"]["code"], "stale_revision")
        self.assertEqual(stale["current_revision"], 2)
        self.assertIn("revision 1 is unavailable", stale["error"]["message"])
        self.assertEqual(unauthorized["error"]["code"], "invalid_input")
        self.assertNotIn("undisclosed", encode(unauthorized))
        self.assertEqual(current["data"]["next_offset"], 1)

    def test_handoff_omits_artifacts_the_parent_cannot_read(self):
        model = ScriptedModel(
            delegate("发布主清单审查"),
            reply(call("publish_area_review", {"sources": {"area_schedule": 1}, "expected_revision": 0})),
            finish(text="审查完成。"),
            reply(call("read_artifact", {"key": AREA_REPORT_KEY, "revision": 1})),
            finish(text="已收到审查摘要。"),
        )
        coordinator = Agent("lead", "Coordinate", "lead", delegates=("reviewer",))
        reviewer = Agent("reviewer", "Publish area reports", "reviewer", tools=(PUBLISH_AREA_REVIEW.name,),
                         read_keys=(AREA_REPORT_KEY,), delegated_task_type="area_review")
        runtime = Runtime(model, self.store, (coordinator, reviewer), (PUBLISH_AREA_REVIEW,),
                          load_prompt=load_prompt, artifacts={AREA_REPORT_KEY: AREA_REPORT},
                          completion_standards={"area_review": AREA_REVIEW})
        with tracing_context(enabled=False):
            task = runtime.graph("lead").invoke({"goal": "委派审查", "task_type": "conversation"})
        handoff, denied, _ = [decode(m["content"]) for m in task["messages"] if m["role"] == "tool"]
        self.assertEqual(handoff["data"]["artifacts"], [])
        self.assertNotIn("completion", handoff["data"])
        self.assertEqual(denied["error"]["code"], "permission_denied")
        self.assertEqual(self.store.read([AREA_REPORT_KEY])[AREA_REPORT_KEY][0], 1)

    def test_publication_replay_returns_reference_without_generating_again(self):
        def generate(read):
            return read(["area_schedule"])["area_schedule"][1]

        def reject(value, read):
            raise ValueError("invalid report")

        args = {"key": "report", "expected_revision": 0, "request": ["publish", 1], "produce": generate}
        with self.assertRaisesRegex(ValueError, "invalid report"):
            self.store.publish("publication", validate=reject, **args)
        self.assertEqual(self.store.read(["report"])["report"], (0, None))
        saved = self.store.publish("publication", validate=None, **args)
        self.store.commit("later", key="report", expected_revision=1, value=[])
        self.assertEqual(self.store.publish("publication", validate=reject, **(args | {"produce": None})), saved)
        self.assertEqual(self.store.read(["report"])["report"], (2, []))

    def test_parent_recovers_published_reference_after_handoff_failure(self):
        receipt = Runtime.receipt

        def interrupt_before_receipt(state, call, result, started):
            if call["function"]["name"] == "delegate":
                raise RuntimeError("parent interrupted")
            return receipt(state, call, result, started)

        model = ScriptedModel(
            delegate("发布主清单审查"),
            reply(call("publish_area_review", {"sources": {"area_schedule": 1}, "expected_revision": 0})),
            finish(text="主清单净面积 25 m²。"),
        )
        with patch.object(Runtime, "receipt", staticmethod(interrupt_before_receipt)):
            with self.assertRaisesRegex(RuntimeError, "parent interrupted"):
                self.run_graph(model, area_goal("发布主清单审查", "area_review"))
        task, _ = self.run_graph(ScriptedModel(finish()), None)
        artifacts = self.receipts(task)[0]["data"]["artifacts"]
        self.assertEqual(artifacts, [{"key": "area_review_report", "revision": 1}])
        self.assertEqual(task.values["status"], "completed")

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
                                      "value": self.memo | {"evidence": "Reviewer 已核对主清单"}})),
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
                         (1, self.memo | {"evidence": "Reviewer 已核对主清单"}))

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
