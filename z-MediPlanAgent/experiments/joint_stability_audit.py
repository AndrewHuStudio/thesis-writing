"""Reconcile the acceptance checkpoints, current artifacts, and private traces."""

import argparse
import asyncio
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langsmith import Client

from core.artifacts import validate_value
from core.observability import PROJECT, settings
from core.store import Store
from experiments.phase09_topology import archive, digest, read
from experiments.topology04_supplement_audit import verify_trace
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.design_issues import ISSUES_KEY
from tools.knowledge_evidence import reference_key
from tools.spatial_topology import SCHEMA_VERSION, SPATIAL_TOPOLOGY, TOPOLOGY_KEY


def independent_areas(brief):
    sums = defaultdict(Decimal)
    missing = []
    for row in brief["rooms"]:
        count, area = (row[key] for key in ("count", "unit_net_m2"))
        if any(item["value"] is None or item["status"] == "pending" for item in (count, area)):
            missing.append(row["id"])
        else:
            sums[row["group_id"]] += Decimal(str(count["value"])) * Decimal(str(area["value"]))
    total = sum(sums.values(), Decimal(0))
    return {"known_net_m2": float(total), "net_m2": None if missing else float(total), "missing_room_ids": missing,
            "groups": {group["id"]: float(sums[group["id"]]) for group in brief["groups"]}}


def read_stage(path):
    result = read(path / "result.json")
    events_path = path / "events.jsonl"
    if digest(events_path) != result["events_sha256"]:
        raise ValueError(f"Event file changed: {path}")
    events = [json.loads(row) for row in events_path.read_text("utf-8").splitlines() if row.startswith('{"kind"')]
    tools = [row for row in events if row["kind"] == "tool_result"]
    observed = [{key: row.get(key) for key in ("task_id", "child_id", "specialist", "resume_from")}
                for row in events if row["kind"] == "delegated"]
    result["observed_delegations"] = observed
    result["model_calls_by_agent"] = dict(Counter(row["agent"] for row in events if row["kind"] == "model_finished"))
    return result, tools


def area_receipts(tools, revision, area):
    result = []
    for row in tools:
        receipt = row["receipt"]
        if receipt["tool"] != "read_design_brief_areas" or not receipt["ok"]:
            continue
        data = receipt["data"]
        if data["artifact"]["revision"] != revision:
            continue
        stats = data["area_statistics"]
        groups = {item["value"]["group_id"]: item["value"]["known_net_m2"] for item in data["items"]}
        result.append({"agent": row["agent"], "stats": stats, "groups": groups,
                       "matches_independent_net": stats["net_m2"] == area["net_m2"],
                       "matches_independent_groups": all(area["groups"].get(key) == value for key, value in groups.items())})
    return result


def references(brief, tools):
    reads = {(reference_key(item["reference"]), support)
             for row in tools if row["agent"] == "analyst" and
             row["receipt"]["tool"] == "read_knowledge_evidence" and row["receipt"]["ok"]
             for item in row["receipt"]["data"].get("evidence_references", [])
             for support in item["available_support"]}
    return [{"collection": key, "item": {k: v for k, v in row.items() if k in {"id", "from_id", "to_id", "relation"}},
             "evidence": entry,
             "read_by_analyst": (reference_key(entry["reference"]), entry["support"]) in reads}
            for key in ("rooms", "requirements", "relationships") for row in brief[key]
            for entry in row.get("knowledge_evidence", [])]


def measure(folder, tools):
    baseline = read(folder / "baseline.json")
    before_brief = baseline[BRIEF_KEY]["value"] or {"rooms": []}
    before_topology = baseline[TOPOLOGY_KEY]["value"] or {}
    store = Store(folder / "project.sqlite3")
    rev, brief, stale = store.describe([BRIEF_KEY])[BRIEF_KEY]
    topo_rev, topology, topo_stale = store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY]
    ledger = store.describe([ISSUES_KEY])[ISSUES_KEY][1] or {"issues": {}}
    topo_source = store.read_revision(TOPOLOGY_KEY, topo_rev)[2] if topo_rev else []
    measure = {"formal_brief": rev, "formal_topology": topo_rev, "brief_stale": stale, "topology_stale": topo_stale,
               "topology_source": topo_source, "issues": list(ledger["issues"].values()), "artifact_validation": {}}
    for key, artifact, value, outdated in ((BRIEF_KEY, DESIGN_BRIEF, brief, stale),
                                           (TOPOLOGY_KEY, SPATIAL_TOPOLOGY, topology, topo_stale)):
        if value is None or outdated:
            continue
        try:
            validate_value(key, artifact, value, store.read)
            measure["artifact_validation"][key] = {"ok": True}
        except ValueError as error:
            measure["artifact_validation"][key] = {"ok": False, "error": str(error)}
    if brief:
        net = independent_areas(brief)
        rooms = {row["id"]: row for row in brief["rooms"]}
        original = {row["id"]: row for row in before_brief["rooms"]}
        measure.update(area=net, receipt_matches=area_receipts(tools, rev, net),
                       knowledge_evidence=references(brief, tools), site=brief["site"],
                       formal_room_changes=[{"id": key, "before": original.get(key), "after": rooms.get(key)}
                                            for key in sorted(rooms.keys() | original.keys())
                                            if original.get(key) != rooms.get(key)],
                       revision_feedback=brief.get("revision_feedback", []))
    old_ids = {row["id"] for row in before_topology.get("instances", [])}
    current_ids = {row["id"] for row in (topology or {}).get("instances", [])}
    initial_revision = baseline[TOPOLOGY_KEY]["revision"]
    measure.update(geometry_ready=bool(topology and not topo_stale and topology.get("schema_version") == SCHEMA_VERSION
                                      and topology["geometry_readiness"]["status"] == "ready"),
                   previous_topology_invalidated=bool(initial_revision and store.read_revision(TOPOLOGY_KEY, initial_revision)[1]),
                   vanished_instance_ids=sorted(old_ids - current_ids), added_instance_ids=sorted(current_ids - old_ids),
                   instances=len(current_ids), blockers=(topology or {}).get("geometry_readiness", {}).get("blockers", []))
    return measure


async def audit(folder, client, project_id):
    stages, all_tools = [], []
    for path in sorted(folder.glob("*/result.json")):
        stage, tools = read_stage(path.parent)
        all_tools.extend(tools)
        cli = stage["cli"] or {}
        stage.pop("state")
        stage["path"] = path.parent.name
        if url := cli.get("trace_url"):
            stage["trace"] = await verify_trace(client, project_id, url, stage["task_id"])
        stages.append(stage)
    return {"case": read(folder / "scenario.json")["case"], "run_directory": folder.name,
            "stages": stages, "outcome": measure(folder, all_tools)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cfg = settings()
    client = Client(api_key=cfg["LANGSMITH_API_KEY"], api_url=cfg.get("LANGSMITH_ENDPOINT"),
                    workspace_id=cfg.get("LANGSMITH_WORKSPACE_ID"), timeout_ms=25_000)
    project_id = str(client.read_project(project_name=PROJECT).id)

    async def collect():
        return await asyncio.gather(*(audit(path.parent, client, project_id)
                                      for path in sorted(args.folder.glob("*/scenario.json"))))

    archive(args.output, {"project": PROJECT, "cases": asyncio.run(collect())})


if __name__ == "__main__":
    main()
