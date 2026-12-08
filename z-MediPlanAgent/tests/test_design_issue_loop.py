"""Exercise the normal graph from a blocked topology to versioned recheck."""

from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.feedback import issue_id
from core.store import Store
from experiments.analyst_topology_feedback import baseline, check, quantity
from mediplan import continue_graph, graph_config, mediplan
from test_requirements import create
from test_runtime import ScriptedModel, call, finish, reply
from test_spatial_topology import publication
from tools.design_brief import BRIEF_KEY
from tools.design_issues import ISSUES_KEY, REPORT_ISSUE, VERIFY_ISSUE
from tools.spatial_topology import TOPOLOGY_KEY


def delegate(agent, **scope):
    return reply(call("delegate", {"agent": agent, "assignment": "Check and respond using the formal versions",
                                   "task_scope": {"operation": "revise", **scope}}))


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
    diagnosis = ScriptedModel(
        delegate("topology"), reply(call(REPORT_ISSUE, issue)),
        reply(call(VERIFY_ISSUE, verification | {"artifact_refs": sources})), finish("blocked"),
        reply(call("read_artifact", {"key": ISSUES_KEY, "revision": 1, "path": ["issues", identifier]})),
        finish("needs_input", "Confirm the proposed change"),
    )
    repair = ScriptedModel(
        delegate("analyst", respond_to_issue_ids=[identifier]), create(0, 1, {"rooms": [waiting]}),
        reply(call("publish_design_brief", {"expected_revision": 1, "draft_revision": 1,
                                           "issue_responses": [{"issue_id": identifier, "change": "补设科内候诊"}]})),
        finish(), delegate("topology", recheck_issue_ids=[identifier], brief_revision=2),
        reply(call("compare_design_brief", {"before_revision": 1, "after_revision": 2})),
        publication(1, 2, patch), finish(), reply(call(VERIFY_ISSUE, verification)), finish(), finish(),
    )
    config = graph_config(str(uuid4()))
    options = {"stream_mode": "custom", "subgraphs": True, "durability": "sync", "version": "v1"}
    with SqliteSaver.from_conn_string(str(store.path)) as saver, tracing_context(enabled=False):
        graph = mediplan(diagnosis, store, checkpointer=saver)
        events = [event for _, event in graph.stream({"goal": "Verify design feedback", "task_type": "conversation"},
                                                     config, **options)]
        assert graph.get_state(config).values["status"] == "needs_input"
    with SqliteSaver.from_conn_string(str(store.path)) as saver, tracing_context(enabled=False):
        graph = mediplan(repair, Store(store.path), checkpointer=saver)
        resumed, command = continue_graph(graph.get_state(config), "Approve the 12 m² clinical waiting area")
        assert resumed
        events.extend(event for _, event in graph.stream(command, config, **options))
        assert graph.get_state(config).values["status"] == "completed"
    receipts = [event["receipt"] for event in events if event["kind"] == "tool_result"]
    assert [item["error"]["code"] for item in receipts if not item["ok"]] == ["unchanged_issue_sources", "completion_unverified"]
    comparison, = [item["data"] for item in receipts if item["tool"] == "compare_design_brief"]
    assert comparison["changes"]["rooms"] == {"added": ["clinical_wait"], "removed": [], "changed": []}
    handoffs = [item["data"] for item in receipts if item["tool"] == "delegate"]
    assert handoffs[0]["status"] == "blocked" and {"key": ISSUES_KEY, "revision": 1} in handoffs[0]["artifacts"]
    assert handoffs[-1]["status"] == "completed"
    original = store.read_revision(ISSUES_KEY, 1)[0]["issues"][identifier]
    assert original["verification"] is None
    assert store.read_revision(ISSUES_KEY, 2)[0]["issues"][identifier]["status"] == "resolved"
    report = check(store)
    assert all(value for key, value in report.items() if key != "current_versions"), report
