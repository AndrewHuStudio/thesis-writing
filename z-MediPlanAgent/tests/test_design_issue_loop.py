"""Check issue reporting, revision and re-verification against real tool receipts."""
import pytest
from core.tools import ToolError
from test_requirements import BriefCheck
from test_spatial_topology import TopologyCheck
from core.feedback import issue_id
from core.store import Store
from experiments.analyst_topology_feedback import baseline, check, quantity
from tools.design_brief import BRIEF_KEY
from tools.design_issues import ISSUES_KEY, REPORT_ISSUE, VERIFY_ISSUE
from tools.spatial_topology import TOPOLOGY_KEY


def test_blocked_topology_feedback_survives_handoff_revision_and_recheck(tmp_path):
    store = Store(tmp_path / "feedback.sqlite3")
    baseline(store)
    sources = [{"key": BRIEF_KEY, "revision": 1}, {"key": TOPOLOGY_KEY, "revision": 1}]
    category, rule_id, entities = "missing_function", "R12", ["R12", "clinical", "consult"]
    identifier = issue_id(sorted((BRIEF_KEY, TOPOLOGY_KEY)), ["topology", category, rule_id], entities)
    issue = {"expected_revision": 0, "artifact_refs": sources, "category": category, "rule_id": rule_id,
             "affected_entities": entities, "severity": "blocking", "suggested_agent": "lead",
             "evidence": {"observation": "诊疗组缺少科内候诊", "basis": "任务书 R12 及诊疗组清单",
                          "recommended_change": "增设一处 12 m² 的科内候诊"}}
    waiting = {"id": "clinical_wait", "name": "科内候诊", "group_id": "clinical", "count": quantity(1, "已授权"),
               "unit_net_m2": quantity(12, "已授权")}
    previous = store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][1]
    node = previous["nodes"][0] | {"id": "clinical_wait", "room_id": "clinical_wait", "name": "科内候诊",
                                  "semantics": previous["nodes"][0]["semantics"] | {"type": "hall"}}
    edge = previous["relations"][0]
    patch = {"nodes": [node], "remove_relations_ids": ["public_consult"],
             "relations": [edge | {"id": "public_clinical", "from_id": "public_wait", "to_id": "clinical_wait"},
                           edge | {"id": "clinical_consult", "from_id": "clinical_wait", "to_id": "consult"}]}
    verification = {"expected_revision": 1, "issue_id": identifier, "outcome": "resolved", "evidence": "已查 R12 两段通行边",
                    "artifact_refs": [{"key": key, "revision": 2} for key in (BRIEF_KEY, TOPOLOGY_KEY)]}
    review = TopologyCheck(store, "revise")
    review.accepted(REPORT_ISSUE, **issue)
    review.rejected("unchanged_issue_sources", VERIFY_ISSUE, **(verification | {"artifact_refs": sources}))
    with pytest.raises(ToolError):
        review.completion()
    revision = BriefCheck(Store(store.path), "revise", respond_to_issue_ids=[identifier])
    revision.create(0, 1, {"rooms": [waiting]})
    revision.publish(1, 1, issue_responses=[{"issue_id": identifier, "change": "Add clinical waiting area"}])
    revision.completion()
    recheck = TopologyCheck(store, "revise", recheck_issue_ids=[identifier], brief_revision=2)
    comparison = recheck.accepted("compare_design_brief", before_revision=1, after_revision=2)
    recheck.publish(1, 2, patch)
    with pytest.raises(ToolError):
        recheck.completion()
    recheck.accepted(VERIFY_ISSUE, **verification)
    recheck.completion()
    assert comparison["changes"]["rooms"] == {"added": ["clinical_wait"], "removed": [], "changed": []}
    original = store.read_revision(ISSUES_KEY, 1)[0]["issues"][identifier]
    assert original["verification"] is None
    assert store.read_revision(ISSUES_KEY, 2)[0]["issues"][identifier]["status"] == "resolved"
    report = check(store)
    assert all(value for key, value in report.items() if key != "current_versions"), report
