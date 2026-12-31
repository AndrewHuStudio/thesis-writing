"""Role-facing knowledge and the revision boundary. No model calls."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from graph.state import initial, publish
from graph.context import messages
from graph.workflow import build, route, finish
from infrastructure.data import fingerprint, Denied
from infrastructure.deepseek import request_body, request_manifest
from langgraph.checkpoint.memory import InMemorySaver
from test_graph import Script


private = dict(id="a" * 64, pages=[4, 5], kind="clause", title="private-title",
               document="private-doc", text="private-excerpt", version="f" * 64)
fact = dict(kind="clause", interpretation="接待台的空间检查", effects=["turning_clearance"])


def fixture():
    state = initial("诊疗人员到达诊室，后勤供应。请设置发药窗口。", {}, [], "design")
    state["brief"] = {"rooms": [dict(id="c", access=["staff", "patient"]), dict(id="h", access=["patient"])]}
    return state


class ProfessionalDecisions(unittest.TestCase):
    def test_each_role_can_locate_and_inspect_without_exposing_the_private_source(self):
        for role in ("lead", "analyst", "topology", "layout"):
            with self.subTest(role=role):
                calls = [("transfer", dict(target=role, reason="核对依据"))] if role != "lead" else []
                model = Script(*calls, ("find_evidence", dict(query="接待台")),
                               ("read_evidence", dict(ref="K1")), ("pause", dict(reason="复核")))
                with patch("services.knowledge_index.search", return_value=[private]), \
                        patch("services.knowledge_index.read", return_value=private), \
                        patch("services.knowledge_facts.interpret", return_value=fact):
                    result = build(model, InMemorySaver()).invoke(fixture(), {"configurable": {"thread_id": role}})
                self.assertIn(role, result["references"][0]["read_by"])
                last = model.sent[-1]
                body = request_body(last["messages"], last["tools"])
                self.assertIn(fact["interpretation"], str(body))
                self.assertNotIn("private-", str(body))
                self.assertNotIn(private["version"], str(body))
                self.assertIn("read_evidence", request_manifest(body)["tools"])
                self.assertNotIn("private-", str(result))

    def test_explicit_need_changes_only_dependent_work_and_cannot_be_forged(self):
        from agents.knowledge import record_decision
        state = fixture() | dict(role="topology", prediction={"model": "MLP"}, topology={"v": 1},
                                 candidate={"id": "x"}, review={"ok": True})
        args = dict(ref="commission", target="c", effect="required_access", actor="staff", status="adopt",
                    reason="医护需在此诊疗", basis="诊疗人员到达诊室")
        for invalid in [dict(basis="不存在的条款"), dict(target="x"), dict(actor="bad"), dict(ref="K1")]:
            _, artifact = record_decision.func(state=state, **(args | invalid))
            self.assertIsNone(artifact)
        _, artifact = record_decision.func(state=state, **args)
        with self.assertRaises(ValueError):
            publish(state, "layout", artifact)
        after = state | publish(state, "topology", artifact)
        self.assertEqual(after["prediction"], state["prediction"])
        for key in ("topology", "candidate", "review"):
            self.assertIsNone(after[key])
        self.assertIn("required_access", str(messages(after | {"role": "layout"})))
        self.assertEqual(after["decisions"][0]["brief_digest"], fingerprint(state["brief"]))

    def test_fact_must_be_read_and_cannot_be_substituted_or_silently_expire(self):
        from agents.knowledge import find_evidence, read_evidence, record_decision
        from services.decisions import apply_review
        state = fixture() | dict(role="analyst")
        args = dict(ref="K1", target="h", status="adopt", effect="turning_clearance", reason="服务位需要回转检查")
        with patch("services.knowledge_index.search", return_value=[private]), \
                patch("services.knowledge_index.read", return_value=private) as read, \
                patch("services.knowledge_facts.interpret", return_value=fact):
            for tool, data in [(find_evidence, dict(query="接待")), (read_evidence, dict(ref="K1"))]:
                self.assertIsNone(record_decision.func(state=state, **args)[1])
                _, art = tool.func(state=state, **data)
                state.update(publish(state, state["role"], art))
            self.assertIsNone(record_decision.func(state=state | {"role": "lead"}, **args)[1])
            self.assertIsNone(record_decision.func(state=state, **(args | {"effect": "low_counter"}))[1])
            _, art = record_decision.func(state=state, **args)
            state.update(publish(state, "analyst", art))
            report = dict(ok=True, pending=[])
            apply_review(state, report)
            self.assertIn("turning_clearance", str(report["pending"]))
            state.update(role="lead", candidate=dict(id="v1"), review=dict(ok=True, candidate_id="v1"))
            read.side_effect = Denied("evidence_withdrawn")
            apply_review(state, report)
            self.assertFalse(report["ok"])
            with self.assertRaisesRegex(ValueError, "依据"):
                route(state, "finish", finish(reason="完成"), ["lead"])
            self.assertIn("失效", str(messages(state)))

    def test_brief_revision_requires_rebinding_and_keeps_original_author(self):
        from agents.knowledge import record_decision
        from services.decisions import blockers
        state = fixture() | dict(role="analyst")
        args = dict(ref="commission", target="c", effect="required_access", actor="staff", status="adopt",
                    reason="医护诊疗", basis="诊疗人员到达诊室")
        _, art = record_decision.func(state=state, **args)
        state.update(publish(state, "analyst", art))
        changed = deepcopy(state["brief"])
        changed["rooms"][0]["min_area"] = 13
        state.update(publish(state, "analyst", {"brief": changed}))
        self.assertTrue(blockers(state))
        args["replaces"] = "D1"
        self.assertIsNone(record_decision.func(state=state | dict(role="topology"), **args)[1])
        _, art = record_decision.func(state=state, **args)
        state.update(publish(state, "analyst", art))
        self.assertFalse(blockers(state))
        self.assertEqual(len(state["decisions"]), 1)
        self.assertEqual(state["decisions"][0]["owner"], "analyst")

    def test_old_binding_blocks_post_revision_design_until_reconsidered(self):
        from agents.knowledge import record_decision
        from graph.workflow import role_node, TEAMS
        from agents.layout.tools import TOOLS
        state = fixture() | dict(role="analyst")
        args = dict(ref="commission", target="c", effect="required_access", actor="staff", status="adopt",
                    reason="医护诊疗", basis="诊疗人员到达诊室")
        _, art = record_decision.func(state=state, **args)
        state.update(publish(state, "analyst", art))
        state["brief"]["rooms"][0]["min_area"] = 16
        model = Script(("pause", dict(reason="待责任人核对")))
        act = role_node(model, "layout", TEAMS["design"], TOOLS)
        act(state | {"role": "layout"}, {"configurable": {"thread_id": "stale"}})
        names = [r["function"]["name"] for r in model.sent[0]["tools"]]
        self.assertNotIn("solve", names)
        self.assertIn("transfer", names)

    def test_new_lookup_does_not_launder_exhausted_geometry_attempts(self):
        from graph.workflow import role_node, TEAMS
        from agents.layout.tools import TOOLS
        state = fixture() | dict(role="layout", turn=5, events=[
            dict(role="layout", turn=i, action="solve", note="unknown attempt_limit", published=[])
            for i in (1, 2, 3)
        ] + [dict(role="layout", turn=4, action="find_evidence", note="找到依据", published=["references"])])
        model = Script(("pause", dict(reason="应转交")))
        role_node(model, "layout", TEAMS["design"], TOOLS)(state, {"configurable": {"thread_id": "no-reset"}})
        self.assertNotIn("solve", [r["function"]["name"] for r in model.sent[0]["tools"]])

    def test_nonbinding_guidance_is_an_inspection_item_not_a_pass(self):
        from agents.knowledge import find_evidence, read_evidence, record_decision
        from services.decisions import apply_review
        state = fixture() | dict(role="layout")
        reviewed = dict(kind="clause", interpretation="核查开启后的通行条件", effects=[])
        with patch("services.knowledge_index.search", return_value=[private]), \
                patch("services.knowledge_index.read", return_value=private), \
                patch("services.knowledge_facts.interpret", return_value=reviewed):
            for tool, data in [(find_evidence, dict(query="通行")), (read_evidence, dict(ref="K1")),
                               (record_decision, dict(ref="K1", target="h", status="adopt",
                                                      effect="review_item", reason="检查门开启后剩余通道"))]:
                reply, art = tool.func(state=state, **data)
                self.assertIsNotNone(art, reply)
                state.update(publish(state, state["role"], art))
            report = dict(ok=True, pending=[])
            apply_review(state, report)
            self.assertIn("review_item:h:D1", report["pending"])
            self.assertIn("核查开启后的通行条件", str(messages(state | dict(role="lead"))))
            self.assertNotIn("private-", str(report))


    def test_replacing_a_decision_expires_an_old_answer_in_both_action_and_reminder(self):
        from graph.signals import signals
        from graph.coordination import stale_product
        state = fixture() | dict(role="lead", decisions=[dict(id="D1")], versions={"decisions": 2})
        item = dict(id="Q1", source="lead", target="analyst", answer_versions={"decisions": 1})
        state["awaiting"] = [item]
        self.assertEqual(stale_product(state, item), "decisions")
        self.assertIn("Q1", signals(state).get("答复依据已失效", []))

    def test_decision_is_consumed_after_a_real_toolnode_handoff(self):
        from research.phase3_evidence import evidence
        state = fixture()
        state.update(candidate=dict(id="old"), review=dict(ok=True), topology={"v": 1},
                     versions={"candidate": 1, "topology": 1, "review": 1})
        model = Script(("transfer", dict(target="analyst", reason="核实通路")),
                       ("record_decision", dict(ref="commission", target="c", effect="required_access",
                                               actor="staff", status="adopt", reason="医护需要进入该房间",
                                               basis="诊疗人员到达诊室")),
                       ("transfer", dict(target="topology", reason="请落实决定")),
                       ("pause", dict(reason="缺少现场条件")))
        result = build(model, InMemorySaver()).invoke(state, {"configurable": {"thread_id": "changing"}})
        self.assertEqual(result["decisions"][0]["owner"], "analyst")
        self.assertIn("required_access", model.sent[-1]["messages"][1]["content"])
        self.assertIsNone(result["candidate"])
        self.assertEqual(result["events"][1]["invalidated"], ["topology", "candidate", "review"])
        self.assertIn("record_decision", str(evidence(result)))
