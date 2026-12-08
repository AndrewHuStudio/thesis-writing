"""Run a real-model Analyst–Topology feedback case with synthetic project data."""

import argparse
import asyncio
import json
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langgraph.checkpoint.sqlite import SqliteSaver

from core.artifacts import validate_value
from core.model import ApiyiModel
from core.observability import observe, settings, trace_url
from core.store import Store
from mediplan import graph_config, mediplan
from tools.design_brief import BRIEF_KEY
from tools.design_issues import ISSUES_KEY
from tools.publish_topology import build_topology
from tools.spatial_topology import SPATIAL_TOPOLOGY, TOPOLOGY_KEY


GOAL = (
    "这是合成验收项目。已提供正式任务书和旧的空间拓扑。请核实诊室的到诊路径能否履行任务书 R12，"
    "如遇专业冲突，由对应专业角色给出可追溯的处理意见。若发现诊疗组缺少 R12 所需的科内候诊，授权补设"
    "一处净面积 12 平方米的科内候诊（使用稳定房间 ID clinical_wait），保留已有诊室、公候、入口和各自的"
    "面积及数量，不需要再次确认该补设授权。交付当前有效的空间拓扑、原问题及基于实际新成果的复验结果。"
    "如果进行上游返工，保留版本对应和具体修改记录。可使用已有的实例关系预测做辅助。无需网络文献检索，"
    "不要求几何生成或合规审查。"
)
KEYS = [BRIEF_KEY, TOPOLOGY_KEY, ISSUES_KEY]


def quantity(value, basis):
    return {"value": value, "status": "user_confirmed", "basis": basis}


def baseline(store):
    unknown = {"value": None, "status": "pending", "basis": "本案例未提供该数值"}
    rooms = [
        {"id": identifier, "name": name, "group_id": group, "count": quantity(1, "合成项目确认"),
         "unit_net_m2": quantity(area, "合成项目确认")}
        for identifier, name, group, area in (("consult", "普通诊室", "clinical", 18),
                                               ("public_wait", "公共候诊", "public", 24))
    ]
    brief = {"summary": "合成门诊流线任务书", "groups": [{"id": "clinical", "name": "诊疗组"},
                                                          {"id": "public", "name": "公共组"}],
             "rooms": rooms, "site": {"site_m2": quantity(300, "合成项目确认"),
                                       "buildable_footprint_m2": unknown, "target_gross_floor_m2": unknown},
             "relationships": [], "project_revision": None, "open_questions": [],
             "requirements": [{"id": "R12", "kind": "access", "entity_ids": ["consult", "clinical"],
                               "description": "普通诊室只能经诊疗组的科内候诊直接进入，公共候诊不直通诊室。",
                               "priority": "required", "status": "user_confirmed", "basis": "合成项目业主确认"}]}
    store.seed({BRIEF_KEY: brief})

    def node(key, name, group, room, kind):
        return {"id": key, "name": name, "group_id": group, "room_id": room, "quantity": 1,
                "semantics": {"type": kind, "level": "unknown", "known": "confirmed", "scope": "outpatient",
                              "functional_zone": "Z02"}, "basis_ids": ["design"]}

    def relation(key, start, end):
        return {"id": key, "from_id": start, "to_id": end, "kind": "access", "via_ids": [], "basis_ids": ["design"]}

    patch = {"summary": "待校验的旧拓扑", "nodes": [node("consult", "普通诊室", "clinical", "consult", "consultation"),
                  node("public_wait", "公共候诊", "public", "public_wait", "hall"),
                  node("entry", "入口", "public", None, "entrance")],
             "groups": [row | {"basis_ids": ["design"]} for row in brief["groups"]],
             "relations": [relation("entry_public", "entry", "public_wait"),
                           relation("public_consult", "public_wait", "consult")],
             "circulation": [],
             "constraints": [{"id": "c12", "kind": "access", "priority": "hard", "entity_ids": ["consult", "clinical"],
                              "description": brief["requirements"][0]["description"], "applies_when": "门诊运行",
                              "basis_ids": ["requirement"]}],
             "basis": [{"id": "design", "kind": "design_judgment", "reference": None, "statement": "初步方案"},
                       {"id": "requirement", "kind": "brief_requirement", "reference": "R12", "statement": "核验门诊到诊路径"}],
             "open_questions": []}
    args = {"expected_revision": 0, "brief_revision": 1, "patch": patch}
    store.publish("synthetic-baseline", key=TOPOLOGY_KEY, expected_revision=0, request=args,
                  produce=lambda read: build_topology(args, read),
                  validate=lambda value, read: validate_value(TOPOLOGY_KEY, SPATIAL_TOPOLOGY, value, read),
                  dependencies=SPATIAL_TOPOLOGY.dependencies)


def save(folder, name, value):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check(store):
    versions = store.describe(KEYS)
    brief_rev, brief, brief_stale = versions[BRIEF_KEY]
    topo_rev, topology, topo_stale = versions[TOPOLOGY_KEY]
    ledger = versions[ISSUES_KEY][1] or {"issues": {}}
    issues = list(ledger["issues"].values())
    rev0_brief, _, _ = store.read_revision(BRIEF_KEY, 1)
    rev0_topology, rev0_stale, _ = store.read_revision(TOPOLOGY_KEY, 1)
    added = next((row for row in brief["rooms"] if row["id"] == "clinical_wait"), None)
    connected = {frozenset((row["from_id"], row["to_id"])) for row in topology["relations"] if row["kind"] == "access"}
    original_entry = next(row for row in rev0_topology["relations"] if row["id"] == "entry_public")
    current_entry = next((row for row in topology["relations"] if row["id"] == "entry_public"), {})
    entry_preserved = (all(current_entry.get(key) == value for key, value in original_entry.items() if key != "basis_ids")
                       and set(original_entry["basis_ids"]) <= set(current_entry.get("basis_ids", ())))
    consult = next((row["id"] for row in topology["nodes"] if row["room_id"] == "consult"), "")
    waiting = next((row["id"] for row in topology["nodes"] if row["room_id"] == "clinical_wait"), "")
    retained = [row for row in topology["instances"] if row["id"] in {item["id"] for item in rev0_topology["instances"]}]
    issue_response = {row["issue_id"] for row in brief.get("revision_feedback", [])}
    return {"current_versions": {key: row[0] for key, row in versions.items()},
            "brief_revised": brief_rev > 1 and not brief_stale and added is not None and added["unit_net_m2"]["value"] == 12,
            "upstream_confirmed_rooms_preserved": all(row in brief["rooms"] for row in rev0_brief["rooms"]),
            "no_reverse_dependency": all(row["key"] != TOPOLOGY_KEY for row in store.read_revision(BRIEF_KEY, brief_rev)[2]),
            "new_topology_rebased": topo_rev > 1 and not topo_stale and topology["brief_revision"] == brief_rev and rev0_stale,
            "unaffected_relation_and_instances_preserved": entry_preserved
            and sorted(retained, key=lambda row: row["id"]) == sorted(rev0_topology["instances"], key=lambda row: row["id"]),
            "consult_via_clinical_wait": frozenset((consult, waiting)) in connected
            and frozenset((waiting, "public_wait")) in connected
            and frozenset((consult, "public_wait")) not in connected,
            "issue_rechecked": any(row["issue_id"] in issue_response and (row.get("verification") or {}).get("outcome") == "resolved"
                                   and {"key": TOPOLOGY_KEY, "revision": topo_rev} in row["verification"]["artifact_refs"]
                                   and {"key": BRIEF_KEY, "revision": brief_rev} in row["verification"]["artifact_refs"]
                                   for row in issues)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output.resolve()
    output.mkdir(parents=True)
    database = output / "project.sqlite3"
    store = Store(database)
    baseline(store)
    save(output, "baseline.json", store.describe(KEYS))
    configuration = settings()
    model = ApiyiModel.from_env(configuration)
    task = str(uuid4())
    config = graph_config(task)
    save(output, "run.json", {"model": model.name, "task_id": task, "goal": GOAL, "seed": None,
                              "task_budget": 95, "synthetic": True})
    trace_link = None
    try:
        with SqliteSaver.from_conn_string(str(database)) as saver, (output / "events.jsonl").open("w", encoding="utf-8") as log:
            graph = mediplan(model, store, checkpointer=saver)
            try:
                with observe(configuration, task, enabled=True, synthetic=True) as trace_run:
                    for _, event in graph.stream({"goal": GOAL, "task_type": "conversation", "task_budget": 95}, config,
                                                 stream_mode="custom", subgraphs=True, durability="sync", version="v1"):
                        log.write(json.dumps(event, ensure_ascii=False) + "\n")
                        log.flush()
                        if event["kind"] in {"delegated", "tool_result"}:
                            print(event["kind"], event.get("specialist") or event["receipt"]["tool"], flush=True)
            finally:
                snapshot = graph.get_state(config).values
                save(output, "lead.json", {key: snapshot.get(key) for key in ("status", "result", "completion_result")})
            trace_link = asyncio.run(trace_url(trace_run[0], trace_run[1], trace_run[2]))
            save(output, "trace.json", {"url": trace_link, "run_id": str(trace_run[2])})
    finally:
        save(output, "current.json", store.describe(KEYS))
        for key, (latest, _, _) in store.describe(KEYS).items():
            save(output, f"{key}-history.json", [store.read_revision(key, rev) for rev in range(1, latest + 1)])
        report = check(store)
        save(output, "check.json", report)
        print(report, flush=True)
    assert trace_link and all(result for key, result in report.items() if key != "current_versions")


if __name__ == "__main__":
    main()
