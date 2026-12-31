"""Actual graph boundaries for simultaneous retrievals and model-only supplements."""
import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from graph.context import messages
from graph.state import initial
from graph.workflow import build, role_node, TEAMS
from infrastructure.deepseek import request_body, request_manifest
from test_graph import Script


def answer(name, args):
    return AIMessage("", tool_calls=[dict(id=f"tool{i}", name=name, args=item)
                                     for i, item in enumerate(args)])


class BatchScript:
    def __init__(self, *responses):
        self.sent = []
        self.responses = iter(responses)

    def invoke(self, **kwargs):
        self.sent.append(kwargs)
        return next(self.responses)


class ResearchTurn(unittest.TestCase):
    def test_dictionary_can_join_evidence_reads_but_not_prediction_or_writes(self):
        from graph.workflow import _research_batch
        calls = answer("read_evidence", [{}, {"ref": "K1"}, {"ref": "K2"}, {"ref": "K3"}]).tool_calls
        calls[0]["name"] = "prediction_dictionary"
        available = {"prediction_dictionary", "read_evidence", "predict_access", "publish_topology"}
        self.assertTrue(_research_batch(calls, available, {}, []))
        self.assertFalse(_research_batch(calls, {"read_evidence"}, {}, []))
        self.assertFalse(_research_batch(calls + [dict(calls[-1], id="fifth", args={"ref": "K4"})],
                                         available, {}, []))
        for name in ("prediction_dictionary", "predict_access", "publish_topology"):
            other = dict(calls[0], name=name, id="other")
            self.assertFalse(_research_batch([calls[0], other], available, {}, []))

    def test_batched_retrieval_and_read_keep_numbers_across_pause(self):
        records = [dict(id=f"local-id{i}", version="only-local", pages=[i], text="local original")
                   for i in (1, 2, 3)]
        locate = answer("find_evidence", [dict(query="轮椅"), dict(query="诊室")])
        read = answer("read_evidence", [dict(ref="K1"), dict(ref="K3")])
        model = BatchScript(locate, read, answer("pause", [dict(reason="核对结果")]))
        cfg = {"configurable": {"thread_id": "split"}}
        graph = build(model, InMemorySaver(), "solo")
        with patch("services.knowledge_index.search", side_effect=[records[:2], records[1:]]), \
             patch("services.knowledge_index.read", side_effect=[records[0], records[2]]), \
             patch("services.knowledge_facts.interpret",
                   return_value=dict(kind="clause", effects=["low_counter"], interpretation="检查工作面")):
            graph.invoke(initial("分别核查", {}, [], "solo"), cfg, interrupt_after=["receive"])
            self.assertEqual(len(model.sent), 1)
            result = graph.invoke(None, cfg)
        self.assertEqual(len(model.sent), 3)
        refs = result["references"]
        self.assertEqual([r["ref"] for r in refs], ["K1", "K2", "K3"])
        self.assertEqual([r["pages"] for r in refs], [[1], [2], [3]])
        self.assertEqual([bool(r["read_by"]) for r in refs], [True, False, True])
        self.assertEqual([e["turn"] for e in result["events"]], [1, 1, 2, 2, 3])
        for request in model.sent[1:]:
            thread = request["messages"]
            self.assertNotIn("local", str(thread))
            self.assertEqual([row.get("tool_call_id") for row in thread[-2:]], ["tool0", "tool1"])
            self.assertEqual(len(thread[-3]["tool_calls"]), 2)
        self.assertIn("K3", model.sent[1]["messages"][-1]["content"])

    def test_disallow_mixed_mutations_reserved_state_and_oversize(self):
        for calls in ([dict(query="a"), dict(query="b", state={})],
                      [dict(query=str(i)) for i in range(5)], [dict(query="a"), dict(query="a")],
                      [dict(query="a"), dict(bad=True)]):
            attempt = answer("find_evidence", calls)
            if "bad" in calls[-1]:
                attempt.tool_calls[-1]["name"] = "transfer"
            model = BatchScript(attempt, answer("pause", [dict(reason="核查")]))
            with patch("services.knowledge_index.search") as search:
                graph = build(model, InMemorySaver(), "solo")
                result = graph.invoke(initial("任务", {}, [], "solo"), {"configurable": {"thread_id": "bad"}})
                search.assert_not_called()
                self.assertEqual(result["events"][0]["action"], "invalid")

    def test_mlp_supplement_only_visible_for_current_prediction_and_keeps_receipt(self):
        from agents.topology.tools import TOOLS
        for method in (None, "Frequency", "MLP"):
            state = initial("任务", {}, [], "design") | dict(role="topology")
            if method:
                state["prediction"] = dict(method=method, relation="access", score_meaning="logit", candidates=[])
            model = Script(("pause", dict(reason="待核")))
            role_node(model, "topology", TEAMS["design"], TOOLS)(state, {"configurable": {"thread_id": "t"}})
            sent = model.sent[0]
            manifest = request_manifest(request_body(sent["messages"], sent["tools"]))
            self.assertEqual("lookup_access" in manifest["tools"], method == "MLP")
        state["events"] = [dict(action="predict_access", turn=1, role="topology", note="ok",
                                published=["prediction"]),
                           dict(action="lookup_access", turn=2, role="topology", note="ok", published=[])]
        state["history"] = {"topology": [[dict(role="tool", name="lookup_access", content="advisory")]]}
        self.assertEqual(messages(state)[-1]["content"], "advisory")

    def test_mixed_readonly_batch_preserves_searches_and_recalled_checks_after_handoff(self):
        batch = answer("find_evidence", [dict(), dict(query="接待")])
        batch.tool_calls[0]["name"] = "check_program"
        lookup = answer("read_evidence", [dict(ref="K1"), dict(query="门诊")])
        lookup.tool_calls[1]["name"] = "search_knowledge"
        model = BatchScript(batch, lookup, answer("pause", [dict(reason="核对记录")]))
        graph = build(model, InMemorySaver(), "solo")
        source = dict(id="secret-key", pages=[7], version="private-hash", text="local text")
        page = dict(id="page", page=5, version="private-version", scope="private")
        check = dict(kind="clause", interpretation="核对低位台面", effects=["low_counter"])
        with patch("services.knowledge_index.search", return_value=[source]), \
             patch("services.knowledge_index.read", return_value=source), \
             patch("services.knowledge_facts.interpret", return_value=check), \
             patch("services.knowledge.search", return_value=[page]), \
             patch("services.knowledge.read_many", return_value={"page": page}):
            state = graph.invoke(initial("接待", {}, [], "solo"), {"configurable": {"thread_id": "mixed"}})
        self.assertEqual(state["searches"], {"门诊": "已定位"})
        self.assertEqual(state["events"][0]["action"], "check_program")
        self.assertEqual(len(model.sent), 3)
        state.update(history={})
        state["events"].extend(dict(role="analyst", turn=i, action="invalid", note="调整")
                               for i in range(4, 9))
        prompt = messages(state)[1]["content"]
        self.assertIn("low_counter", prompt)
        self.assertIn("核对低位台面", prompt)
        self.assertNotIn("private", prompt)
        self.assertNotIn("local text", prompt)
        self.assertNotIn("核对低位台面", messages(state | {"role": "lead"})[1]["content"])
        state["references"][0]["read_by"]["analyst"] = "expired"
        self.assertNotIn("核对低位台面", messages(state)[1]["content"])

    def test_alert_on_research_without_deliverable(self):
        state = initial("接待", {}, [], "solo") | dict(turn=17)
        from graph.signals import signals
        self.assertEqual(signals(state).get("无新成果剩余轮次"), 7)
        self.assertNotIn("无新成果剩余轮次", signals(state | {"progress": 16}))

    def test_independent_new_decisions_are_numbered_in_order_and_each_checked(self):
        def item(target, actor="staff"):
            return dict(ref="commission", effect="required_access", status="adopt", target=target, actor=actor,
                        reason="医护临床工作需要", basis="诊疗人员到达诊室")
        items = [item("c1"), item("c2"), item("c3", "dirty"), item("c4"), item("c5")]
        model = BatchScript(answer("transfer", [dict(target="topology", reason="核对通行")]),
                            answer("record_decision", items), answer("pause", [dict(reason="核对记录")]))
        graph = build(model, InMemorySaver())
        cfg = {"configurable": {"thread_id": "decisions"}}
        state = initial("诊疗人员到达诊室", {}, [], "design")
        state["brief"] = dict(rooms=[dict(id=f"c{i}", access=["staff"]) for i in range(1, 6)])
        state.update(topology={"old": True}, candidate={"id": "previous"}, review={"ok": True})
        graph.invoke(state, cfg, interrupt_after=["receive"])
        self.assertEqual(len(model.sent), 2)
        first = graph.get_state(cfg).values
        self.assertIsNone(first["topology"])
        result = graph.invoke(None, cfg)
        self.assertEqual([(row["id"], row["target"]) for row in result["decisions"]],
                         [("D1", "c1"), ("D2", "c2"), ("D3", "c4"), ("D4", "c5")])
        self.assertEqual(len(model.sent), 3)
        self.assertIn("未登记", model.sent[2]["messages"][-3]["content"])
        self.assertEqual([e["turn"] for e in result["events"]], [1] + [2] * 5 + [3])
        self.assertEqual(result["versions"]["decisions"], 4)
        self.assertFalse(result["research_batch"])

    def test_only_distinct_same_scope_stale_renewals_can_share_a_turn(self):
        from services.decisions import blockers, decision
        state = initial("医护人员进入诊室", {}, [], "solo")
        state["brief"] = dict(rooms=[dict(id=k, access=["staff"]) for k in ("a", "b")])
        items = [dict(ref="commission", target=k, effect="required_access", actor="staff",
                      status="adopt", peer="", reason="需要医护通行", basis="医护人员进入诊室")
                 for k in ("a", "b")]
        for item in items:
            row = decision(state, replaces="", **item)
            state.setdefault("decisions", []).append(row)
        state["brief"] = state["brief"] | dict(assumptions=["新行程"])
        self.assertIn("本版复核", messages(state)[1]["content"])
        self.assertNotIn("本版复核", messages(state | {"role": "layout"})[1]["content"])
        calls = [dict(item, replaces=f"D{i}", reason="已按新行程核实通行权限")
                 for i, item in enumerate(items, 1)]

        def invoke(actions, s):
            model = BatchScript(answer("record_decision", actions), answer("pause", [dict(reason="核对")]))
            graph = build(model, InMemorySaver(), "solo")
            return graph.invoke(s, {"configurable": {"thread_id": "renew"}})

        refreshed = invoke(calls, state)
        self.assertEqual(blockers(refreshed), [])
        self.assertEqual([r["id"] for r in refreshed["decisions"]], ["D1", "D2"])
        self.assertEqual(len(blockers(state)), 2)
        for change in (dict(replaces=""), dict(replaces="D1"), dict(actor="dirty"),
                       dict(status="reject"), dict(basis="人员进入诊室")):
            result = invoke([calls[0], calls[1] | change], state)
            self.assertEqual(result["events"][0]["action"], "invalid")
            self.assertEqual(result["decisions"], state["decisions"])
        current = state | {"decisions": refreshed["decisions"]}
        self.assertNotIn("本版复核", messages(current)[1]["content"])
        self.assertEqual(invoke(calls, current)["events"][0]["action"], "invalid")

    def test_revised_knowledge_cannot_be_renewed_as_unchanged_after_brief_change(self):
        from graph.workflow import _research_batch
        from services.decisions import blockers
        rows = [dict(ref="K1", id="D"+k, owner="analyst", status="adopt", effect="review_item",
                     target=k, fact_digest="first", brief_digest="old") for k in ("1", "2")]
        calls = answer("record_decision", [
            dict(ref="K1", status="adopt", effect="review_item", target=r["target"],
                 reason="本版原项复核", replaces=r["id"]) for r in rows]).tool_calls
        state = initial("依据", {}, [], "solo") | dict(decisions=rows, brief=dict(rooms=[]))
        for digest, expected in [("first", True), ("changed", False), (None, False)]:
            state["references"] = [dict(ref="K1", read_by={"analyst": digest})]
            self.assertEqual(_research_batch(calls, {"record_decision"}, state, blockers(state)), expected)

    def test_batch_cannot_overwrite_a_decision_or_change_a_professional_product(self):
        for extra in (dict(replaces="D1"), dict(reason="重复")):
            entry = dict(ref="commission", target="c", effect="required_access", actor="staff",
                         status="adopt", reason="医护需要到达", basis="医护人员到达")
            calls = answer("record_decision", [entry, dict(entry, **extra)])
            state = initial("医护人员到达", {}, [], "solo") | dict(brief=dict(rooms=[dict(id="c", access=["staff"])]))
            model = BatchScript(calls, answer("pause", [dict(reason="核对记录")]))
            result = build(model, InMemorySaver(), "solo").invoke(state, {"configurable": {"thread_id": "mutate"}})
            self.assertEqual(result["events"][0]["action"], "invalid")
            self.assertNotIn("decisions", result)

    def test_topology_can_compare_distinct_actor_rankings_in_one_turn(self):
        from test_lookup_access import fixture
        before = fixture()
        state = initial("评估服务范围", {}, [], "design") | before
        state.update(events=[dict(role="topology", turn=1, action="predict_access", note="排序",
                                  published=["prediction"])], turn=1)
        model = BatchScript(answer("transfer", [dict(target="topology", reason="比对")]),
                            answer("lookup_access", [dict(actor="staff", target="c01"),
                                                    dict(actor="patient", target="c01")]),
                            answer("pause", [dict(reason="复核")]))
        result = build(model, InMemorySaver()).invoke(state, {"configurable": {"thread_id": "lookups"}})
        self.assertEqual(result["prediction"], before["prediction"])
        self.assertEqual([e["action"] for e in result["events"][2:]], ["lookup_access", "lookup_access", "pause"])
        staff, patient = model.sent[2]["messages"][-2:]
        self.assertIn('"actor":"staff"', staff["content"])
        self.assertNotIn('"peer":"w"', staff["content"])
        self.assertIn('"peer":"w"', patient["content"])
