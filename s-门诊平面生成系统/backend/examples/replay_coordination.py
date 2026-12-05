"""Controlled Lead responses, real scheduling, projections, evidence and CLI receipts."""

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch


HERE = Path(__file__).resolve().parent


def run(runtime):
    os.environ.setdefault("MEDIPLAN_RESOURCE_ROOT", str(HERE.parents[2]))
    sys.path.insert(0, str(runtime))
    from agents.requirements.design_research import research_scope
    from agents.requirements.research_evidence import conditions, evidence_query, prior_report, retain_report
    from domain.floor_draft import fingerprint
    from domain.inputs import DesignError
    from integrations.resources import read_vocabulary
    from orchestration.concept_generation import concept_options, revise_concept_candidate
    from orchestration.coordinator import available, coordinate_turn
    from orchestration.coordinator_graph import execute_rhino_coordinate
    from orchestration.floor_receipt import prepare_floor_requirements
    from orchestration.mediplan import execute_turn
    from orchestration.topology_request import topology_request

    fixture = json.loads((HERE / "community_concept.json").read_text(encoding="utf-8"))
    floor = fixture["floor"]
    def graph_for(draft):
        return topology_request(dict(floor_draft=draft, research=fixture["research"], use_gcn=False),
                                False, lambda _: None)
    graph = graph_for(floor)
    source = dict(floor=floor, topology=graph, client_actions=True, topology_graphs=True, has_topology=True)
    goal = "请帮我生成门诊平面"
    def coordinate(message, *lines, **extra):
        def model(config, prompt, data, publish, *, reader):
            return reader(iter([next(responses) + "\n", "受控回放"]), publish)
        responses = iter(lines)
        with patch("orchestration.coordinator.stream_chat", side_effect=model):
            return execute_rhino_coordinate(source | dict(message=message) | extra, None, lambda _: None)

    premature = coordinate(goal, "final", "final")
    assert premature["status"] == "partial" and premature["task_state"]["deliverable"] == "plan"
    assert premature["task_state"]["remaining"] and "平面" in premature["message"]
    assert coordinate("请交付当前图谱", "final")["status"] == "completed"
    for text in (goal, "能帮我生成门诊平面吗？"):
        reply = coordinate(text, 'generate_concept {"candidate_id":"central","reason":"仅试排共用走廊版本"}')
        assert reply["status"] == "waiting" and reply["execution_authorization"]["candidate_id"] == "central"
    with patch("orchestration.coordinator.ask_json", return_value=dict(action="revise_topology",
               message="修正图谱", assignment=dict(candidate_id="central", reason="按本轮委托修正为共用走廊"))):
        recovered = coordinate(goal, "revise_topology")
    assert recovered["topology_task"]["candidate_repair"]["candidate_id"] == "central"
    immutable = deepcopy(source)
    read = available(source | dict(message="先只读解释现有图谱，先不出图"), set())
    assert not read & {"generate_concept", "generate_plan", "revise_topology", "revise_floor", "propose_floor"}
    assert coordinate("请先解释现有图谱，先不出图", "final")["task_state"]["outcome"] == "answered"
    assert immutable == source
    options = {r["candidate_id"]: r for r in concept_options(floor, graph, read_vocabulary())}
    issue = options["separated"]["finding"]
    assert issue["blocking"] and len(issue["spaces"]) == 14 and options["central"]["supported"]
    repair = dict(base_checksum=graph["checksum"], candidate_id="central", reason="委托改为可落位图谱")
    revised = revise_concept_candidate(floor, graph, repair)
    assert revised["revision"] == graph["revision"] + 1 and revised["repair"]["recheck"] == "projection_passed"
    assert revised["selected"] == "central" and revised["parent_checksum"] == graph["checksum"]
    def rejected(call):
        try:
            call()
        except DesignError as exc:
            return str(exc)
        raise AssertionError("Expected version or authority rejection")
    rejected(lambda: revise_concept_candidate(floor, revised, repair))
    rejected(lambda: coordinate(goal, "final", design_result=dict(action="revise_topology", status="待确认拓扑", version="obsolete")))
    rejected(lambda: coordinate(goal, "final", decision_dispatch=True, session_id="A", document_id=2,
                               dispatch_decision=dict(session_id="A", document_id=1, id="other")))
    changed = deepcopy(floor)
    changed["site"]["entries"].append(dict(changed["site"]["entries"][0], id="entry-2", point_m=[32, 0]))
    changed["approvals"]["site"] = fingerprint(changed["site"])
    two_entry_graph = graph_for(changed)
    assert not any(row["supported"] for row in concept_options(changed, two_entry_graph, read_vocabulary()))
    limited = coordinate(goal, "final", "final", floor=changed, topology=two_entry_graph)
    assert limited["task_state"]["outcome"] == "limited" and "多个已标记入口" in limited["message"]
    broken = deepcopy(floor)
    broken["site"]["setback"]["ring_m"] = [[0,0],[1,1],[1,0],[0,1],[0,0]]
    rejected(lambda: graph_for(broken))
    message = "项目改为深圳新建社区门诊"
    with patch("orchestration.coordinator.stream_chat", return_value=dict(action="final", message="已经记录")):
        reply, state = coordinate_turn(None, source | dict(message=message), lambda _: None)
    project, topics = research_scope(None, state)
    scope = prepare_floor_requirements("revise_floor", state, [])["project_task"]["project_facts"]
    assert scope["items"]["location"]["value"] == project["location"] == "深圳"
    assert project["construction"] == "新建" and "generate_concept" not in available(state, set())
    checked = fixture["research"]["standards"]
    context = conditions(checked["project_conditions"], checked["topics"])
    state = dict(message="查询规范")
    query = evidence_query("standards", state, context)
    retain_report(state, "standards", checked, query, context)
    reused = prior_report(state, "standards", query)
    assert reused and reused["gaps"] and reused["applicability"] == "pending"
    context["project"]["location"] = "深圳"
    changed_report = prior_report(state, "standards", evidence_query("standards", state, context), context)
    assert changed_report["project_conditions"]["location"] == "深圳" and changed_report["gaps"]
    assert all(row["review_status"] == "awaiting_architect" for row in changed_report["clauses"])
    assert changed_report["clauses"][0]["pdf_sha256"] == checked["clauses"][0]["pdf_sha256"]

    actions = iter(['revise_topology {"candidate_id":"central","reason":"按委托修正交通候选"}',
                    'generate_concept {"candidate_id":"central","reason":"落实修正后的首选"}', 'final'])
    def decide(config, prompt, data, publish, *, reader):
        return reader(iter([next(actions) + "\n", "按当前专业回执执行"]), publish)
    with patch("orchestration.coordinator.stream_chat", side_effect=decide), patch("orchestration.coordinator_graph.api_config", return_value=None):
        turn = execute_turn(source | dict(message=goal), True, lambda _: None)
    report = turn["artifacts"]["report"]
    assert turn["status"] == "completed" and turn["coordination"]["task_state"]["outcome"] == "delivered"
    assert turn["artifacts"]["topology"]["checksum"] == report["topology"]["selected_design"]["checksum"]
    assert report["verification"]["candidate_id"] == turn["artifacts"]["topology"]["selected"] == "central"
    return dict(premature=premature["status"], read_only=sorted(read), capability_issue=issue["code"],
                formal_applicability=changed_report["applicability"], revised_city=project["location"],
                cli_steps=[[row["node"], row["action"], row["status"]] for row in turn["steps"]],
                report_version=report["topology"]["selected_design"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=HERE.parent)
    print(json.dumps(run(parser.parse_args().runtime.resolve()), ensure_ascii=False, indent=2))
