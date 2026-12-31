"""Synthetic event records, never a live commission or a model run."""
from copy import deepcopy
import json
import unittest

from research.phase3_evidence import evidence


class Phase3Evidence(unittest.TestCase):
    def test_legacy_resolution_and_answer_are_not_checks(self):
        state = dict(turn=4, status="paused", issues=[], awaiting=[
            dict(id="Q3", source="layout", target="topology", response="private")], events=[
            dict(turn=1, role="layout", action="transfer", target="analyst", issue="private"),
            dict(turn=2, role="analyst", action="transfer", target="layout", resolved=["Q1"]),
            dict(turn=3, role="layout", action="transfer", target="topology", issue="private"),
            dict(turn=4, role="topology", action="transfer", target="layout",
                 resolved=["Q3"], answers={"Q3": "private"}, versions={"topology": 2}),
        ])
        report = evidence(state)
        self.assertEqual(report["issues"]["Q1"]["status"], "legacy_resolved")
        self.assertEqual(report["issues"]["Q3"]["status"], "awaiting")
        self.assertEqual(report["issue_counts"]["answers"], 1)
        self.assertEqual(report["issue_counts"]["checks"], 0)
        self.assertEqual(report["issues"]["Q3"]["history"][-1]["versions"], {"topology": 2})
        self.assertEqual(report["awaiting"], ["Q3"])
        self.assertNotIn("private", json.dumps(report))

    def test_reassignment_ruling_return_and_review_keep_the_same_number(self):
        state = dict(turn=6, events=[
            dict(turn=1, role="layout", action="transfer", target="lead", issue="private"),
            dict(turn=2, role="lead", action="transfer", target="topology",
                 refer=["Q1"], rulings={"Q1": "private"}),
        ], issues=[dict(id="Q1", source="layout", target="topology")])
        pending = evidence(state)
        self.assertEqual(pending["active"], ["Q1"])
        self.assertEqual(pending["issues"]["Q1"]["target"], "topology")
        self.assertEqual(pending["issue_counts"]["checks"], 0)
        state.update(issues=[], events=state["events"] + [
            dict(turn=3, role="topology", action="transfer", target="layout", answers={"Q1": "private"}),
            dict(turn=4, role="layout", action="transfer", target="topology", reopen=["Q1"]),
            dict(turn=5, role="topology", action="transfer", target="lead", answers={"Q1": "private"}),
            dict(turn=6, role="lead", action="finish", checks={"Q1": "private"}),
        ])
        report = evidence(state)
        self.assertEqual(report["active"], [])
        self.assertEqual(report["issue_counts"]["checks"], 1)
        self.assertEqual(report["issue_counts"]["answers"], 2)
        self.assertEqual(report["issues"]["Q1"]["status"], "check_recorded")
        self.assertEqual([e["action"] for e in report["issues"]["Q1"]["history"]],
                         ["opened", "refer", "rulings", "answers", "reopen", "answers", "checks"])
        self.assertEqual(report["transfers"]["layout"], {"lead": 1, "topology": 1})
        self.assertNotIn("private", json.dumps(report))

    def test_version_counters_survive_invalidation_and_human_events_share_turns(self):
        state = dict(turn=2, status="paused", versions={"brief": 2, "topology": 1},
                     brief={"rooms": ["private"]}, topology=None, commission="private",
                     messages=["private"], history={"operator": "private"}, events=[
            dict(turn=1, role="topology", action="publish_topology", published=["topology"],
                 versions={"brief": 1, "topology": 1}),
            dict(turn=1, role="operator", action="feedback", note="private"),
            dict(turn=2, role="analyst", action="publish_brief", published=["brief"],
                 versions={"brief": 2, "topology": 1}),
            dict(turn=2, role="user", action="resume", note="private"),
        ])
        original = deepcopy(state)
        report = evidence(state)
        self.assertEqual(report["turn"], 2)
        self.assertEqual(report["status"], "paused")
        self.assertEqual([e["turn"] for e in report["timeline"]], [1, 1, 2, 2])
        self.assertEqual(report["timeline"][2]["invalidated"], {"topology": 1})
        self.assertEqual(report["human"], {"feedback": 1, "resume": 1})
        self.assertEqual(report["versions"], {"brief": 2, "topology": 1})
        self.assertEqual(report["current_versions"], {"brief": 2})
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(state, original)

    def test_only_measured_failures_and_no_raw_receipts(self):
        state = dict(turn=7, events=[
            dict(turn=1, role="layout", action="solve", published=[], note=
                 'unknown · {"code":"attempt_limit","deepest_placed":4,"attempts":80,"token":"private"}'),
            dict(turn=2, role="layout", action="solve", published=[], note="infeasible · private"),
            dict(turn=3, role="layout", action="solve", published=[], note="unknown · private"),
            dict(turn=4, role="layout", action="invalid", failure="incomplete_response"),
            dict(turn=5, role="layout", action="invalid", note="private"),
            dict(turn=6, role="layout", action="solve", published=["candidate"], note="private"),
            dict(turn=7, role="lead", action="inspect_plan", published=["review"], note="private"),
        ])
        report = evidence(state)
        self.assertEqual(report["failures"], {"attempt_limit": 1, "infeasible": 1, "unknown": 1,
                                             "incomplete_response": 1, "invalid": 1})
        self.assertEqual(report["timeline"][0]["deepest_placed"], 4)
        self.assertNotIn("deepest_placed", report["timeline"][2])
        self.assertNotIn("private", json.dumps(report))

    def test_tool_errors_are_not_searches_or_design_outcomes(self):
        error = "工具执行失败，请核对参数与专业输入。"
        state = dict(turn=4, events=[
            dict(turn=1, role="layout", action="solve", published=[], note=error),
            dict(turn=2, role="analyst", action="publish_brief", published=[], note=error),
            dict(turn=3, role="layout", action="solve", published=[], note="旧版非结构化回执"),
            dict(turn=4, role="layout", action="solve", published=[],
                 note='unknown · {"code":"attempt_limit","attempts":12}'),
        ])
        report = evidence(state)
        self.assertEqual(report["failures"], {"tool_error": 2, "unclassified": 1, "attempt_limit": 1})
        self.assertEqual([row.get("attempts") for row in report["timeline"]], [None, None, None, 12])

    def test_review_result_and_candidate_match_are_separate_facts(self):
        state = dict(turn=3, candidate={"id": "current"}, review={"candidate_id": "private", "ok": True},
                     events=[
                         dict(turn=1, role="topology", action="publish_topology", published=[]),
                         dict(turn=2, role="layout", action="solve", published=[], note="invalid · private"),
                         dict(turn=3, role="layout", action="solve", published=[], note="private"),
                     ])
        report = evidence(state)
        self.assertEqual(report["review"], {"ok": True, "matches_candidate": False})
        self.assertEqual(report["failures"], {"publish_topology_unpublished": 1, "invalid_input": 1,
                                             "unclassified": 1})
        self.assertNotIn("private", json.dumps(report))
        state["review"] = None
        self.assertIsNone(evidence(state)["review"])
