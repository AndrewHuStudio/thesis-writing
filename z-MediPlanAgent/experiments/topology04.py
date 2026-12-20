"""Exercise Topology through the production CLI using private traced synthetic cases."""

import argparse
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.artifacts import validate_value
from core.store import Store
from experiments.phase09_topology import archive, digest
from experiments.topology03b import execution_metrics
from experiments.topology03b_cases import CASE_DEFINITIONS, MULTI, SMALL, case_input
from experiments.topology03b_review import review
from experiments.topology04_open import OPEN_GOAL, PREDICTION_GOAL, evaluate_open, open_case
from tools.design_brief import BRIEF_KEY
from tools.publish_topology import build_topology
from tools.spatial_topology import SPATIAL_TOPOLOGY, TOPOLOGY_KEY


ROOT = Path(__file__).resolve().parents[1]
OPEN_CASES = ("tool_choice", "open_large")
CASES = ("primary", "multi", "revision", "mapping", *OPEN_CASES)
STEPS = 80
NEW_GOAL = (
    "请依据当前正式任务书完成本层门诊的空间组织，并交付能由 Layout 接手的实例级拓扑。"
    "保留正式房间数量，说明各功能组及实际出入流线。在现有授权内自主决定需要哪些专业工具和证据，"
    "自行处理发现的方案问题，必要时提交可追溯的上游反馈。请交付当前有效成果与实际完成验证。"
    "本次任务止于拓扑交接。"
)
REVISE_GOAL = (
    "请审查当前版本的门诊拓扑是否落实同版正式任务书。定位会影响交接的实际问题，"
    "在任务书范围内自主作局部修订并复验。保留未受影响的空间身份和有效组织，让成果达到 Layout 交接条件。"
)


def revision_case(store, *, missing_mapping=False):
    staff_spaces = tuple(row for row in MULTI if row[0] in {"staff_entry", "staff_hall"})
    case = {
        "label": "双入口家庭医学门诊改造",
        "spaces": SMALL + staff_spaces,
        "site": (1200, 600, 360),
        "access": (("hallway", "register"), ("hallway", "wait"), ("wait", "exam"), ("staff_hall", "nurse")),
        "separate": (("exam", "toilet"), ("hallway", "staff_hall")),
        "relations": (("wait", "treat"), ("hallway", "toilet")),
        "professional_avoid": (("staff_entry", "hallway"), ("entry", "staff_hall")),
        "flows": (("patient-consult", "patient", ("entry", "hallway", "wait", "exam"), True),
                  ("patient-treatment", "patient", ("entry", "hallway", "wait", "treat"), True),
                  ("staff-nurse", "staff", ("staff_entry", "staff_hall", "nurse"), True)),
        "brief_flow": "患者专用入口接公共走廊，患者经候诊到每间诊室及处置室，不经医护走廊。"
                      "医护专用入口接医护走廊到护士工作站，不经公共候诊。挂号与卫生间从公共走廊进入。",
    }
    brief, semantics, rubric = case_input(case)
    store.seed({BRIEF_KEY: brief})
    classifications = {row["room_id"]: row["semantics"] for row in semantics}
    nodes = [{"id": key, "name": label, "group_id": group, "room_id": key, "quantity": count,
              "semantics": classifications[key], "basis_ids": ["design"]}
             for key, label, group, _, _, _, count, _ in case["spaces"]]
    entry_edges = (("entry", "hallway"), ("staff_entry", "staff_hall")) if missing_mapping else (
        ("entry", "staff_hall"), ("staff_entry", "hallway"))
    edges = [*case["access"], *case["relations"], *entry_edges]
    flows = [{"id": key, "kind": kind, "description": key,
              "route": list(route) if missing_mapping else [
                  ("entry" if route[0] == "staff_entry" else "staff_entry"), *route[1:]],
              "basis_ids": ["design" if missing_mapping else "flow_req"]} for key, kind, route, _ in case["flows"]]
    assign = [
        {"id": "patient-entrance", "entrance_node_ids": ["entry"],
         "target_node_ids": ["hallway", "register", "wait", "exam", "treat", "toilet"],
         "transit_node_ids": ["hallway", "wait"], "basis_ids": ["flow_req"]},
        {"id": "staff-entrance", "entrance_node_ids": ["staff_entry"], "target_node_ids": ["staff_hall", "nurse"],
         "transit_node_ids": ["staff_hall"], "basis_ids": ["flow_req"]},
    ]

    def instance(node, index=1):
        return f"brief:{node}:{index}"

    patch = {
        "summary": "既有门诊拓扑，待核对后交接",
        "nodes": nodes,
        "groups": [row | {"basis_ids": ["design"]} for row in brief["groups"]],
        "relations": [{"id": f"access-{i}", "from_id": a, "to_id": b, "kind": "access",
                       "via_ids": [], "basis_ids": ["design"]} for i, (a, b) in enumerate(edges, 1)],
        "circulation": flows,
        "entrance_assignments": assign,
        "constraints": [{"id": "flow-constraint", "kind": "circulation", "priority": "hard",
                         "entity_ids": [row["id"] for row in assign], "description": case["brief_flow"],
                         "applies_when": "门诊日常开放", "basis_ids": ["flow_req"]}],
        "basis": [{"id": "design", "kind": "design_judgment", "reference": None, "statement": "待核对的既有设计"},
                  {"id": "flow_req", "kind": "brief_requirement", "reference": "R-flow", "statement": case["brief_flow"]}],
        "instance_plan": {
            "relations": [{"from_id": instance(a), "to_id": instance(b, index), "kind": "access"}
                          for a, b in edges for index in range(1, 3 if b == "exam" else 2)],
            "circulation": [{"flow_id": flow["id"], "route": [*(instance(node) for node in flow["route"][:-1]),
                                                              instance(flow["route"][-1], index)]}
                            for flow in flows for index in range(1, 3 if missing_mapping and flow["route"][-1] == "exam" else 2)],
            "via": [], "blocking_questions": [],
        },
    }
    args = {"patch": patch, "expected_revision": 0, "brief_revision": 1}
    store.publish("topology04-fixture", key=TOPOLOGY_KEY, expected_revision=0, request=args,
                  produce=partial(build_topology, args), validate=partial(validate_value, TOPOLOGY_KEY, SPATIAL_TOPOLOGY),
                  dependencies=SPATIAL_TOPOLOGY.dependencies)
    return brief, rubric


def execute(folder, case_id):
    folder.mkdir(parents=True)
    database = folder / "project.sqlite3"
    store = Store(database)
    revising = case_id in {"revision", "mapping"}
    if revising:
        brief, rubric = revision_case(store, missing_mapping=case_id == "mapping")
    else:
        if case_id in OPEN_CASES:
            brief, rubric = open_case(case_id)
        else:
            brief, _, rubric = case_input(CASE_DEFINITIONS[case_id])
        store.seed({BRIEF_KEY: brief})
    base, before, _ = store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY]
    archive(folder / "input.json", {"brief": brief, "rubric": rubric, "topology_revision": base, "topology": before})
    scope = {"operation": "revise" if revising else "design", "brief_revision": 1, "require_geometry_ready": True}
    goal = {"tool_choice": PREDICTION_GOAL, "open_large": OPEN_GOAL}.get(case_id, REVISE_GOAL if revising else NEW_GOAL)
    command = [sys.executable, "-X", "utf8", str(ROOT / "mediplan.py"), "--db", str(database.resolve()),
               "--trace", "--events", "start", goal, "--task-type", "topology",
               "--task-scope", json.dumps(scope), "--task-steps", str(STEPS)]
    filenames = ["tools/spatial_topology.py", "tools/topology_instance_plan.py", "tools/topology_entrances.py",
                 "tools/publish_topology.py", "agents/topology_completion.py", "prompts/topology.md"]
    if case_id in OPEN_CASES:
        filenames += ["experiments/topology04.py", "experiments/topology04_open.py",
                      "tools/medigraph.py", "tools/topology_gcn.py", "tools/topology_prediction_inputs.py"]
    archive(folder / "run-config.json", {"case": case_id, "goal": goal, "scope": scope, "steps": STEPS,
            "cli": command, "input_sha256": digest(folder / "input.json"),
            "source_sha256": {path: digest(ROOT / path) for path in filenames}})
    events_path = folder / "events.jsonl"
    start = perf_counter()
    with (folder / "cli-result.json").open("xb") as output, events_path.open("xb") as events_log:
        process = subprocess.run(command, stdout=output, stderr=events_log, check=False)
    elapsed = round(perf_counter() - start, 3)
    cli = (folder / "cli-result.json").read_text(encoding="utf-8").strip()
    version, topology, stale = store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY]
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()
              if line.startswith('{"kind"')]
    metrics = execution_metrics(events)
    evaluator = evaluate_open if case_id in OPEN_CASES else review
    evaluation = evaluator(brief, rubric, topology if not stale else None)
    previous_ids = {row["id"] for row in before["instances"]} if before else set()
    current_ids = {row["id"] for row in topology["instances"]} if topology else set()
    archive(folder / "result.json", {
        "case": case_id, "exit_code": process.returncode, "cli": json.loads(cli) if cli else None,
        "revision": version, "topology": topology, "stale": stale, "metrics": metrics, "elapsed_seconds": elapsed,
        "publications": [{"revision": revision, "topology": store.read_revision(TOPOLOGY_KEY, revision)[0]}
                         for revision in range(base + 1, version + 1)],
        "instance_ids_preserved": previous_ids <= current_ids,
        "dependency": store.read_revision(TOPOLOGY_KEY, version)[2] if version else [],
        "evaluation": evaluation, "events_sha256": digest(events_path),
    })
    result = json.loads(cli) if cli else {}
    print(case_id, result.get("status"), version, evaluation["geometry"]["status"], elapsed, flush=True)
    if process.returncode or result.get("status") != "completed" or stale or version <= base:
        raise SystemExit("The run did not complete; evidence retained")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    execute(args.output.resolve(), args.case)
