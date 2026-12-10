"""Prepare isolated, budgeted MediPlan rechecks. Preparation never calls a model."""

import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys

from core.model import ApiyiModel, decode, encode
from core.observability import settings
from core.store import Store
from experiments.analyst_evidence_replay import restore_county_baseline
from experiments.joint_stability_audit import independent_areas
from experiments.phase09_topology import archive, copy_database, read
from tools.design_brief import BRIEF_KEY, brief_evidence_rows
from tools.spatial_topology import TOPOLOGY_KEY


CASES = {
    "county": {"tokens": 140_000, "type": "requirements", "scope": {"operation": "revise"},
               "goal": "请基于当前正式任务书第3版，只将儿科与走道候诊两项依据的表述改清楚，分别交代"
                       "原文已经核实与工程配置、地方适用性、几何净空及消防尚待核实的条件。维持三项专业"
                       "证据、既有房间配置与项目条件。发布并交付新版，核对净面积和证据。"},
    "handoff": {"tokens": 100_000, "type": "read_state", "scope": {"keys": [BRIEF_KEY, TOPOLOGY_KEY]},
                "goal": "基于这个项目已发布的正式任务书和可交接拓扑，交付增加一间普通诊室后的成果。"
                        "说明净面积、拓扑的几何交接状态和实例变化。"},
}


def prepare(source, target):
    target.mkdir(parents=True, exist_ok=False)
    county = Store(target / "county.sqlite3")
    restore_county_baseline(source / "county-evidence-recovered" / "project.sqlite3", county)
    assert county.read([BRIEF_KEY])[BRIEF_KEY][0] == 3
    change = source / "change" / "project.sqlite3"
    copy_database(change, target / "handoff.sqlite3")
    handoff = Store(target / "handoff.sqlite3").describe([BRIEF_KEY, TOPOLOGY_KEY])
    assert handoff[BRIEF_KEY][0] == 2 and handoff[TOPOLOGY_KEY][0] == 6 and not handoff[TOPOLOGY_KEY][2]
    archive(target / "cases.json", CASES)


def evaluate(store, name, baseline):
    rev, brief, stale = store.describe([BRIEF_KEY])[BRIEF_KEY]
    evidence = [entry for row in brief_evidence_rows(brief) for entry in row.get("knowledge_evidence", ())]
    result = {"brief_revision": rev, "brief_stale": stale, "area": independent_areas(brief),
              "evidence_reference_count": len(evidence)}
    if name == "county":
        previous = baseline[BRIEF_KEY][1]
        result.update(rooms_preserved=previous["rooms"] == brief["rooms"],
                      evidence_preserved=[row.get("knowledge_evidence", []) for row in brief_evidence_rows(previous)] ==
                      [row.get("knowledge_evidence", []) for row in brief_evidence_rows(brief)])
    else:
        top_rev, topology, top_stale = store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY]
        result.update(topology_revision=top_rev, topology_stale=top_stale, instances=len(topology["instances"]),
                      readiness=topology["geometry_readiness"]["status"],
                      revisions_preserved=(rev, top_rev) == (baseline[BRIEF_KEY][0], baseline[TOPOLOGY_KEY][0]))
    return result


def run(target, env_file):
    config = settings(env_file)
    model = ApiyiModel.from_agent_config(config)
    if not model.token_reservation or model.token_reservation > min(row["tokens"] for row in CASES.values()):
        raise ValueError("A verified provider input limit and output cap that fit both slices are required")
    if not config.get("LANGSMITH_API_KEY"):
        raise ValueError("Enable LangSmith before running the approved recheck")
    # Exclusive marker prevents an accidental retry from resetting both cases' allowances.
    with (target / "run-started.json").open("x", encoding="utf-8") as marker:
        marker.write('{"started": true}\n')
    archive(target / "run-config.json", {"provider": model.provider, "model": model.name,
                                        "max_input_tokens": model.max_input_tokens,
                                        "max_output_tokens": model.max_output_tokens})
    for name, case in read(target / "cases.json").items():
        database = target / f"{name}.sqlite3"
        store = Store(database)
        baseline = store.read([BRIEF_KEY, TOPOLOGY_KEY])
        command = [sys.executable, "-X", "utf8", "mediplan.py", "--trace", "--events", "--local-research",
                   "--db", str(database)]
        if env_file:
            command.extend(("--env-file", str(env_file)))
        command.extend(("start", "--task-tokens", str(case["tokens"]), "--task-type", case["type"]))
        if case.get("scope"):
            command.extend(("--task-scope", encode(case["scope"])))
        with (target / f"{name}-events.jsonl").open("w", encoding="utf-8") as log:
            proc = subprocess.run([*command, case["goal"]], stdout=subprocess.PIPE, stderr=log, encoding="utf-8")
        terminal = decode(proc.stdout) if proc.stdout.strip() else {}
        events = [decode(line) for line in (target / f"{name}-events.jsonl").read_text("utf-8").splitlines()
                  if line.startswith('{"kind"')]
        archive(target / f"{name}-result.json", {"cli": terminal, "exit_code": proc.returncode,
                                                "events": dict(Counter(event["kind"] for event in events)),
                                                "artifacts": evaluate(store, name, baseline)})
        if proc.returncode or terminal.get("status") != "completed":
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--run-authorized", action="store_true",
                        help="Run paid slices once, after the user authorizes and the endpoint limits are verified")
    args = parser.parse_args()
    prepare(args.source.resolve(), args.target.resolve())
    if args.run_authorized:
        run(args.target.resolve(), args.env_file)


if __name__ == "__main__":
    main()
