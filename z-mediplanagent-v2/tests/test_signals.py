"""Synthetic project receipts exercise advisory context only."""
from copy import deepcopy
import json
import unittest

from graph.signals import signals
from graph.state import initial


class Signals(unittest.TestCase):
    def test_access_is_not_a_journey_and_missing_coverage_is_advisory(self):
        self.s["brief"] = dict(rooms=[dict(access=["patient", "staff", "staff"])],
                               journeys=[dict(actor="patient"), dict(actor="patient")])
        before = deepcopy(self.s)
        for role in ("lead", "layout", "analyst", "topology"):
            hint = signals(self.s | {"role": role})["行程覆盖"]
            self.assertEqual(hint["已声明"], {"patient": 2})
            self.assertEqual(hint["有权限但无专项行程"], ["staff"])
        self.assertEqual(self.s, before)
        self.s["brief"]["journeys"].append(dict(actor="staff"))
        self.assertNotIn("行程覆盖", signals(self.s))

    def setUp(self):
        self.s = initial("私密委托", {}, [], "design")
        self.s.update(role="layout", versions={"brief": 1, "topology": 2},
                      brief={"rooms": []}, topology={"links": []})

    def attempt(self, turn, note, topology=2, published=None):
        self.s["turn"] = turn
        self.s["events"].append(dict(turn=turn, role="layout", action="solve", note=note,
                                     versions={"brief": 1, "topology": topology}, published=published or []))

    def test_first_failure_then_repetition_before_tool_guard(self):
        self.attempt(1, "unknown · attempt_limit", topology=1)
        self.assertEqual(signals(self.s), {})
        note = "unknown · 私密原文 " + json.dumps(dict(
            code="attempt_limit", attempts=100, deepest_placed=4,
            failed_entries=[dict(entry="E", room="R", count=27)], ignored="私密记录"))
        self.attempt(2, note)
        self.attempt(2, note)
        before = deepcopy(self.s)
        first = signals(self.s)
        self.assertEqual(self.s, before)
        self.assertEqual(first, signals(self.s))
        self.assertNotIn("私密", json.dumps(first, ensure_ascii=False))
        trial = first["本版试排"]
        self.assertEqual(trial["未提交次数"], 1)
        self.assertEqual(trial["首轮"], 2)
        self.assertEqual(trial["首轮实测"]["deepest_placed"], 4)
        self.assertEqual(trial["首轮实测"]["failed_entries"], [dict(entry="E", room="R", count=27)])
        self.assertNotIn("可协商", first)
        self.s["events"].append(dict(turn=3, role="layout", action="transfer", target="topology"))
        self.attempt(5, "unknown · 私密原文")
        second = signals(self.s)
        self.assertEqual(second["本版试排"]["未提交次数"], 2)
        self.assertIn("可协商", second)
        self.assertNotIn("无解", str(second))
        self.assertEqual(signals(self.s | {"topology": None}), {})
        self.assertEqual(signals(self.s | {"versions": {"brief": 2, "topology": 2}}), {})
        self.attempt(6, "submitted", published=["candidate"])
        self.assertNotIn("本版试排", signals(self.s))

    def test_reassigned_owner_and_independent_current_reviewer(self):
        pending = dict(id="Q1", source="topology", target="layout", owner="layout")
        current = dict(id="Q2", source="layout", target="analyst", answer_versions={"brief": 1})
        stale = dict(current, id="Q3", answer_versions={"topology": 1})
        self.s.update(issues=[pending], awaiting=[current, stale])
        self.assertEqual(signals(self.s), {"本人待答": ["Q1"], "本人可复核": ["Q2"],
                                           "答复依据已失效": ["Q3"]})
        self.assertEqual(signals(self.s | {"role": "analyst"}), {})
        self.assertEqual(signals(self.s | {"role": "topology"}), {})
        lead = signals(self.s | {"role": "lead", "brief": None})
        self.assertEqual(lead, {"答复依据已失效": ["Q2", "Q3"]})
        self.s.update(issues=[dict(pending, target="lead", owner="lead")], awaiting=[])
        self.assertEqual(signals(self.s), {})
        self.assertEqual(signals(self.s | {"role": "lead"}), {"本人待答": ["Q1"]})

    def test_cross_version_search_is_no_evidence_against_resubmitted_links(self):
        self.s["site"] = {"entrances": [dict(id="A", role="suggested")]}
        self.s["topology"]["links"] = [dict(a="a", b="b", kind="controlled_door")]
        self.attempt(9, "unknown · 私密原文", topology=1)
        self.s["versions"]["brief"] = 3
        for role in ("lead", "topology", "layout"):
            hints = signals(self.s | {"role": role})
            self.assertEqual(hints["跨版试排"]["上次轮次"], 9)
            self.assertIn("不限定门位", hints["跨版试排"]["核对"])
            self.assertNotIn("接驳复核", hints)
            self.assertNotIn("私密", str(hints))
            self.assertNotIn("本版试排", hints)
        self.assertNotIn("跨版试排", signals(self.s | {"topology": None}))
        self.assertNotIn("跨版试排", signals(self.s | {"role": "analyst"}))
        self.s["versions"]["brief"] = 1
        self.attempt(12, "unknown · 已复验")
        self.assertNotIn("跨版试排", signals(self.s))

    def test_delay_and_repeated_actions_warn_without_routing(self):
        self.s.update(turn=11, progress=4)
        self.assertEqual(signals(self.s), {})
        self.s.update(turn=16)
        self.assertEqual(signals(self.s)["连续未更新设计成果轮数"], 12)
        self.assertIn("可协商", signals(self.s))
        self.s.update(progress=16, recent=["private", "other", "private"])
        repeated = signals(self.s)
        self.assertIn("近期重复动作", repeated)
        self.assertNotIn("private", str(repeated))
        self.s.update(recent=[])
        self.assertEqual(signals(self.s), {})

    def test_review_matches_candidate_and_has_no_auto_closure(self):
        self.s.update(role="lead", candidate={"id": "B"}, review={"candidate_id": "A", "ok": True})
        self.assertIn("候选待复核", signals(self.s))
        self.s.update(review={"candidate_id": "B", "ok": False})
        self.assertIn("候选复核未通过", signals(self.s))
        self.s.update(review={"candidate_id": "B", "ok": True})
        self.assertEqual(signals(self.s), {})

    def test_legacy_or_malformed_receipt_does_not_invent_measurements(self):
        self.attempt(1, 'unknown · {"truncated"')
        trial = signals(self.s)["本版试排"]
        self.assertEqual(trial["未提交次数"], 1)
        self.assertNotIn("首轮实测", trial)
        self.assertNotIn("truncated", str(trial))

    def test_tool_errors_and_unstructured_history_are_not_trials(self):
        self.attempt(1, "工具执行失败，请核对参数与专业输入。")
        self.attempt(2, "旧版摘要未记录状态")
        self.attempt(3, 'invalid · 输入错误 {"code":"bad_arguments"}')
        self.attempt(4, '{"attempts": 3}')
        self.assertEqual(signals(self.s), {})
        self.attempt(5, 'unknown · 搜索结束 {"code":"attempt_limit","deepest_placed":3}')
        self.assertEqual(signals(self.s), {"本版试排": {
            "首轮": 5, "未提交次数": 1, "首轮实测": {"deepest_placed": 3},
            "首轮结果": "本次未找到候选，不能据此判定约束冲突。"}})

    def test_historical_export_without_recent(self):
        self.s.pop("recent")
        self.assertEqual(signals(self.s), {})
        self.attempt(1, 'infeasible · 面积不足 {"minimum_area": 85, "buildable_area": 78}')
        self.assertEqual(signals(self.s)["本版试排"]["首轮实测"], {"minimum_area": 85, "buildable_area": 78})
