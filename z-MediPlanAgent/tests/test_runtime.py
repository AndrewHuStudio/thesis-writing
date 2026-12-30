import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langsmith import tracing_context

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.topology import TOPOLOGY
from core.model import ModelError, decode, encode, streamed_message
from core.observability import protected_output
from core.runtime import Agent, Artifact, Runtime
from core.store import StaleState, Store
from core.tools import ToolError
from mediplan import graph_config, load_prompt, mediplan
from tools.area import area_tool


def runtime_for(store, **options):
    """Inspect the registered runtime before graph compilation. No transport or role responses."""
    with patch.object(Runtime, "graph", autospec=True, side_effect=lambda self, *a, **kw: self):
        return mediplan(None, store, **options)


class ToolCheck:
    """Exercise one registered tool at a time, retaining only real execution evidence."""

    def __init__(self, runtime, role, kind="conversation", *, read_only=False, **scope):
        self.runtime = runtime
        self.registry = runtime.registry(runtime.agents[role], role == "lead", read_only=read_only)
        self.events = []
        self.state = dict(agent=role, task_id=str(uuid4()), turn_id=str(uuid4()), work_id=str(uuid4()),
                          parent_task_id=None, steps=0, goal="Check tool contracts", task_start=0,
                          completion_type=kind, completion_scope=runtime.completion_scope(kind, scope),
                          messages=[], evidence=[])

    def tools(self):
        return self.runtime.scoped_tools(self.state, self.registry)

    def execute(self, name, **args):
        self.state["steps"] += 1
        request = call(name, args, str(self.state["steps"]))
        history = self.state["messages"]
        history.append({"role": "assistant", "content": "", "tool_calls": [request]})
        with patch("core.runtime.get_stream_writer", return_value=self.events.append), tracing_context(enabled=False):
            updates = self.runtime.execute(self.state, self.tools())
        history.extend(updates.pop("messages"))
        self.state.update(updates)
        return decode(history[-1]["content"])

    def accepted(self, name, **args):
        receipt = self.execute(name, **args)
        assert receipt["ok"], receipt
        return receipt["data"]

    def rejected(self, code, name, **args):
        receipt = self.execute(name, **args)
        assert not receipt["ok"] and receipt["error"]["code"] == code, receipt
        return receipt["error"]

    def completion(self):
        with patch("core.runtime.get_stream_writer", return_value=self.events.append), tracing_context(enabled=False):
            return self.runtime.validate_completion(self.state).result


def call(name, args, identifier="call_1"):
    return {"id": identifier, "type": "function", "function": {"name": name, "arguments": encode(args)}}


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
        runtime = runtime_for(self.store)
        with self.assertRaises(ToolError):
            runtime.assignment_scope({"agent": "topology", "task_scope": {}})
        lead = ToolCheck(runtime, "lead")
        self.assertNotIn("layout", lead.tools()["delegate"].parameters["properties"]["agent"]["enum"])
        self.assertEqual(runtime.assignment_scope({"agent": "topology", "task_scope": {"operation": "design"}}),
                         {"operation": "design"})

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

    def test_permission_and_completion_require_current_reads(self):
        runtime = runtime_for(self.store)
        lead = ToolCheck(runtime, "lead", "read_state", keys=["area_schedule", "area_alternative"])
        lead.rejected("permission_denied", "check_area", schedule="area_schedule", expected_revision=1)
        lead.rejected("permission_denied", "write_state", key="area_memo", expected_revision=0, value=self.memo)
        lead.accepted("read_state", keys=["area_schedule"])
        with self.assertRaises(ToolError):
            lead.completion()
        lead.accepted("read_state", keys=["area_alternative"])
        lead.completion()
        self.store.commit("changed", key="area_schedule", expected_revision=1, value=[])
        with self.assertRaises(ToolError):
            lead.completion()

    def test_unclassified_task_cannot_complete_without_explicit_scope(self):
        runtime = runtime_for(self.store)
        lead = ToolCheck(runtime, "lead", None)
        with self.assertRaisesRegex(ToolError, "task_type"):
            lead.completion()
        lead.state["completion_type"] = "conversation"
        lead.completion()
        self.assertFalse(lead.state["evidence"])
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))

    def test_batch_refused_before_write(self):
        lead = ToolCheck(runtime_for(self.store), "lead")
        args = dict(key="area_memo", expected_revision=0, value=self.memo)
        lead.state["messages"] = [{"tool_calls": [call("write_state", args, str(i)) for i in range(2)]}]
        with patch("core.runtime.get_stream_writer", return_value=lead.events.append):
            result = lead.runtime.execute(lead.state, lead.tools())
        self.assertEqual([decode(m["content"])["error"]["code"] for m in result["messages"]],
                         ["invalid_batch", "invalid_batch"])
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))

    def test_area_completion_requires_scoped_evidence_and_can_report_adverse_findings(self):
        self.store.commit("duplicate", key="area_schedule", expected_revision=1, value=[self.room, self.room])
        analyst = ToolCheck(runtime_for(self.store), "analyst", "area_analysis", schedules=["area_schedule"])
        for schedule, revision in [("area_alternative", 1), ("area_schedule", 1), ("area_schedule", 2)]:
            with self.assertRaisesRegex(ToolError, "area_schedule"):
                analyst.completion()
            analyst.execute("check_area", schedule=schedule, expected_revision=revision)
        calculation = analyst.completion()["totals"][0]
        self.assertEqual((calculation["status"], calculation["error"]["code"], calculation["source_revision"]),
                         ("issues_found", "duplicate_space", 2))
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))

    def test_delivery_requires_own_write_and_current_source(self):
        runtime = runtime_for(self.store)
        lead = ToolCheck(runtime, "lead", "area_delivery", schedules=["area_schedule"])
        analyst = ToolCheck(runtime, "analyst", "area_analysis", schedules=["area_schedule"])
        analyst.accepted("check_area", schedule="area_schedule", expected_revision=1)
        lead.state["evidence"].extend(analyst.state["evidence"])
        with self.assertRaises(ToolError):
            lead.completion()
        lead.accepted("write_state", key="area_memo", expected_revision=0, value=self.memo)
        lead.completion()
        for schedule in ("area_schedule", "area_alternative"):
            other = ToolCheck(runtime, "lead", "area_delivery", schedules=[schedule])
            with self.assertRaises(ToolError):
                other.completion()
        self.store.commit("changed", key="area_schedule", expected_revision=1, value=[])
        with self.assertRaises(ToolError):
            lead.completion()

    def test_invalid_area_memo_is_rejected_and_valid_value_can_be_saved(self):
        rejected_values = (
            ("25 m²", "area_memo failed schema"),
            (25, "area_memo failed schema"),
            ({"net_m2": 25}, "required fields"),
            (self.memo | {"net_m2": -1}, "area_memo.net_m2"),
            (self.memo | {"net_m2": 24}, "verified total 25"),
            (self.memo | {"source_revision": 2}, "current revision is 1"),
            (self.memo | {"source": "area_alternative"}, "complete source schedule"),
        )
        lead = ToolCheck(runtime_for(self.store), "lead")
        for value, message in rejected_values:
            error = lead.rejected("invalid_artifact", "write_state", key="area_memo", expected_revision=0, value=value)
            self.assertIn(message, error["message"])
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (0, None))
        lead.accepted("write_state", key="area_memo", expected_revision=0, value=self.memo)
        self.assertEqual(self.store.read(["area_memo"])["area_memo"], (1, self.memo))

    def test_state_write_is_idempotent_and_stale_write_rolls_back(self):
        args = {"key": "area_memo", "expected_revision": 0, "value": "legacy memo"}
        legacy = self.store.commit("op", **args)
        with patch.object(Runtime, "operation_id", return_value="op"):
            self.assertEqual(ToolCheck(runtime_for(self.store), "lead").accepted("write_state", **args), legacy)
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
        runtime = Runtime(None, self.store, (agent,), load_prompt=load_prompt, artifacts=artifacts)
        schema = runtime.registry(agent, True)["write_state"].definition()["function"]["parameters"]
        self.assertEqual(schema["properties"]["value"]["anyOf"],
                         [{"type": "array", "title": "table"}, {"type": "string", "title": "note"}])
        author = ToolCheck(runtime, "author")
        author.rejected("invalid_artifact", "write_state", key="table", expected_revision=0, value="invalid")
        author.accepted("write_state", key="table", expected_revision=0, value=[])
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
