"""Graph behavior with recorded decisions only. No network or provider credentials."""
import unittest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from graph.workflow import build
from graph.state import initial, publish


class Script:
    def __init__(self, *calls):
        self.calls = iter(calls)
        self.sent = []

    def invoke(self, **request):
        self.sent.append(request)
        name, args = next(self.calls)
        return AIMessage(content="", tool_calls=[dict(name=name, args=args, id=str(len(self.sent)))])


class Collaboration(unittest.TestCase):
    def test_direct_feedback_survives_pause_without_a_second_delegation(self):
        model = Script(("transfer", dict(target="layout", reason="核对门位")),
                       ("transfer", dict(target="topology", reason="接面不足", issue="入口过窄")),
                       ("pause", dict(reason="需要场地资料")))
        graph = build(model, InMemorySaver())
        config = {"configurable": {"thread_id": "sample"}}
        state = initial("独立样例", {}, [], "design")
        result = graph.invoke(state, config, interrupt_after=["lead"])
        self.assertEqual(len(model.sent), 1)
        self.assertEqual(graph.get_state(config).next, ("layout",))
        graph.invoke(None, config)
        snap = graph.get_state(config)
        self.assertTrue(snap.interrupts)
        self.assertEqual([r["role"] for r in model.sent], ["lead", "layout", "topology"])
        self.assertIn("入口过窄", str(snap.values["issues"]))
        self.assertIn("接面不足", model.sent[-1]["messages"][1]["content"])
        graph.invoke(Command(resume="stop"), config)
        self.assertEqual(graph.get_state(config).values["status"], "stopped")
        self.assertEqual(len(model.sent), 3)

    def test_upstream_change_invalidates_dependents_without_losing_issues(self):
        state = initial("独立样例", {}, [], "design")
        state.update(issues=[{"id": "1"}], brief={"rooms": [1]}, topology={"links": []},
                     prediction={"model": "MLP"}, candidate={"id": "old"}, review={"ok": True})
        changed = state | publish(state, "analyst", {"brief": {"rooms": [2]}})
        self.assertEqual(changed["brief"], {"rooms": [2]})
        for key in ("prediction", "topology", "candidate", "review"):
            self.assertIsNone(changed[key])
        self.assertEqual(changed["issues"], state["issues"])

    def test_different_roles_cannot_publish_each_others_results(self):
        state = initial("按委托履行专业分工", {}, [], "design")
        with self.assertRaisesRegex(ValueError, "role_cannot_publish"):
            publish(state, "lead", {"brief": {"rooms": []}})

    def test_site_feedback_on_same_checkpoint_reaches_the_pending_role(self):
        model = Script(("transfer", dict(target="layout", reason="核实场地")),
                       ("transfer", dict(target="analyst", reason="需要区分场地与净面积")),
                       ("pause", dict(reason="保留现场")))
        graph = build(model, InMemorySaver())
        config = {"configurable": {"thread_id": "same-thread"}}
        graph.invoke(initial("核对委托", {}, [], "design"), config, interrupt_after=["lead"])
        graph.invoke(Command(update={"task": "分开室内外条件"}), config)
        self.assertEqual([r["role"] for r in model.sent], ["lead", "layout", "analyst"])
        self.assertIn("分开室内外条件", str(model.sent[1]["messages"]))
        self.assertEqual(graph.get_state(config).values["turn"], 3)

    def test_feedback_keeps_only_open_identifiers_in_the_schema(self):
        model = Script(("transfer", dict(target="analyst", reason="纠正面积", issue="室外口径")),
                       ("transfer", dict(target="lead", reason="面积已核", resolved=["Q1"], issue="复核通行")),
                       ("finish", dict(reason="误用旧编号", resolved=["Q1"])),
                       ("pause", dict(reason="待核")))
        graph = build(model, InMemorySaver())
        config = {"configurable": {"thread_id": "issue"}}
        graph.invoke(initial("复核口径", {}, [], "design"), config)
        snapshot = graph.get_state(config)
        self.assertEqual(snapshot.values["issues"][0]["id"], "Q2")
        self.assertEqual(snapshot.values["events"][-2]["action"], "invalid")
        names = {t["function"]["name"]: t["function"]["parameters"] for t in model.sent[2]["tools"]}
        self.assertNotIn("finish", names)
        params = names["transfer"]
        self.assertEqual(params["properties"]["resolved"]["items"]["enum"], ["Q2"])
        self.assertEqual(params["properties"]["checks"]["propertyNames"]["enum"], ["Q1"])

    def test_lookup_returns_paired_receipt_and_hides_local_artifacts(self):
        from unittest.mock import patch
        from agents.analyst import tools
        model = Script(("search_knowledge", {"query": "诊室"}), ("pause", dict(reason="补资料")))
        item = dict(id="ref", page=10, version="private-version", scope="private-scope")
        with patch.object(tools.knowledge, "search", return_value=[item]), \
                patch.object(tools.knowledge, "read_many", return_value={"ref": item}):
            graph = build(model, InMemorySaver(), mode="solo")
            result = graph.invoke(initial("检索文献", {}, [], "solo"),
                                  {"configurable": {"thread_id": "local"}})
        self.assertEqual(result["evidence"][0]["scope"], "private-scope")
        messages = model.sent[1]["messages"]
        self.assertEqual(messages[-1]["tool_call_id"], messages[-2]["tool_calls"][0]["id"])
        self.assertNotIn("private-", str(messages))

    def test_identical_failures_with_different_arguments_require_reconsideration(self):
        model = Script(("transfer", dict(target="analyst", reason="请澄清范围")))
        state = initial("按完整委托核对范围", {}, [], "design")
        state.update(role="layout", turn=8, events=[
            dict(role="layout", turn=n, action="solve", note="same failure", published=[])
            for n in (4, 6, 8)
        ])
        from graph.workflow import role_node, TEAMS
        from agents.layout.tools import TOOLS
        act = role_node(model, "layout", TEAMS["design"], TOOLS)
        command = act(state, {"configurable": {"thread_id": "unchanged"}})
        self.assertEqual(command.goto, "analyst")
        self.assertNotIn("solve", [x["function"]["name"] for x in model.sent[0]["tools"]])
