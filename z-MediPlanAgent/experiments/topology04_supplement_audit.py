"""Check supplement evidence from the normal CLI checkpoint and LangSmith trace."""

import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langsmith import Client

from core.artifacts import validate_value
from core.observability import PROJECT, settings
from core.store import Store
from experiments.phase09_topology import archive, digest, read
from tools.spatial_topology import SCHEMA_VERSION, SPATIAL_TOPOLOGY, TOPOLOGY_KEY
from tools.topology_gcn import TOOL_NAME
from tools.topology_semantics import FIELDS


ROOT = Path(__file__).resolve().parents[1]


def prediction_evidence(run, result, checkpoint, sample):
    rows = checkpoint.get("evidence", [])
    events = [json.loads(row) for row in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()
              if row.startswith('{"kind"')]
    successful = [row["receipt"]["tool"] for row in events if row["kind"] == "tool_result" and row["receipt"]["ok"]]
    first_publication = successful.index("publish_spatial_topology") if "publish_spatial_topology" in successful else None
    first_prediction = successful.index(TOOL_NAME) if TOOL_NAME in successful else None
    plans = (result["topology"] or {}).get("instance_plan") or {}
    access = {frozenset((row["from_id"], row["to_id"])) for row in plans.get("relations", []) if row["kind"] == "access"}
    names = {row["id"]: row["name"] for row in sample["brief"]["rooms"]}
    expected = sample["rubric"]["semantic_expected_types"]
    outputs = []
    for row in rows:
        if row["agent"] != "topology" or row["tool"] != TOOL_NAME:
            continue
        arguments = row["arguments"]
        receipt = row["receipt"]
        observed = arguments.get("room_semantics", [])
        checks = [{"room_id": item["room_id"], "room": names[item["room_id"]],
                   "type": item["semantics"]["type"], "accepted_types": expected[item["room_id"]],
                   "ok": item["semantics"]["type"] in expected[item["room_id"]]}
                  for item in observed if item["room_id"] in expected]
        data = receipt.get("data") or {}
        comparisons = [{"candidate": item, "present_in_published_access": frozenset((item["from_id"], item["to_id"])) in access}
                       for item in data.get("candidates", [])]
        outputs.append({"arguments": arguments, "receipt": receipt, "classified_room_count": len(observed),
                        "five_fields_supplied": bool(observed) and all(set(item["semantics"]) == set(FIELDS) for item in observed),
                        "expected_type_checks": checks, "final_access_comparisons": comparisons})
    return {"initial_topology_absent": sample["topology"] is None,
            "brief_has_no_seeded_taxonomy": all("semantics" not in room for room in sample["brief"]["rooms"]),
            "taxonomy_read": "read_topology_taxonomy" in successful,
            "first_successful_prediction_before_publication": first_prediction is not None and
            (first_publication is None or first_prediction < first_publication),
            "prediction_calls": outputs}


def published_wait_routes(topology, rubric):
    if not topology:
        return {}
    rooms = {item["id"]: item["room_id"] for item in topology["instances"]}
    patient_flows = {row["id"] for row in topology["circulation"] if row["kind"] == "patient"}
    waits = set(rubric["clinical_wait"])
    counts = Counter()
    for row in (topology["instance_plan"] or {}).get("circulation", []):
        if row["flow_id"] in patient_flows:
            counts.update(waits & {rooms[key] for key in row["route"]})
    return dict(counts)


async def verify_trace(client, project_id, run_url, task_id):
    trace_id = urlsplit(run_url).path.split("/trace/", 1)[1].split("/")[0]
    for attempt in range(3):
        try:
            trace = await client.traces.list_runs(trace_id, project_id=project_id,
                selects=["ID", "NAME", "RUN_TYPE", "PARENT_RUN_IDS", "METADATA", "TRACE_ID", "INPUTS", "OUTPUTS"])
            break
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(attempt + 1)
    index = {str(span.id): span for span in trace.items or []}
    root = index[trace_id]
    return {"trace_id": trace_id, "project_id": project_id, "span_count": len(index),
            "task_id_matches": (root.metadata or {}).get("task_id") == task_id,
            "parent_links_intact": not root.parent_run_ids and all(
                str(span.trace_id) == trace_id and span.parent_run_ids and
                str(span.parent_run_ids[0]) == trace_id and all(str(key) in index for key in span.parent_run_ids)
                for key, span in index.items() if key != trace_id),
            "payloads_hidden": all(not span.inputs and not (set(span.outputs or {}) - {"usage_metadata"})
                                   for span in index.values()),
            "span_names": dict(Counter(span.name for span in index.values()))}


def audit(run):
    result = read(run / "result.json")
    sample = read(run / "input.json")
    config = read(run / "run-config.json")
    if digest(run / "input.json") != config["input_sha256"] or digest(run / "events.jsonl") != result["events_sha256"]:
        raise ValueError("The recorded inputs or execution evidence changed")
    cli = result["cli"]
    task_id = cli["task_id"]
    inspect_path = run / "inspect.json"
    if not inspect_path.exists():
        command = [sys.executable, "-X", "utf8", str(ROOT / "mediplan.py"), "--db",
                   str(run / "project.sqlite3"), "inspect", task_id]
        output = subprocess.run(command, capture_output=True, encoding="utf-8", check=True)
        archive(inspect_path, json.loads(output.stdout))
    checkpoint = read(inspect_path)
    evidence = prediction_evidence(run, result, checkpoint, sample)
    topology = result["topology"]
    if topology:
        store = Store(run / "project.sqlite3")
        revision, value, stale = store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY]
        if (revision, value, stale) != (result["revision"], topology, result["stale"]):
            raise ValueError("The current SQLite artifact differs from the archived result")
        if not stale:
            validate_value(TOPOLOGY_KEY, SPATIAL_TOPOLOGY, topology, store.read)
    cfg = settings()
    client = Client(api_key=cfg["LANGSMITH_API_KEY"], api_url=cfg.get("LANGSMITH_ENDPOINT"),
                   workspace_id=cfg.get("LANGSMITH_WORKSPACE_ID"), timeout_ms=20_000)
    project_id = str(client.read_project(project_name=PROJECT).id)
    trace = asyncio.run(verify_trace(client, project_id, cli["trace_url"], task_id))
    summary = {"case": result["case"], "status": cli["status"], "schema": topology["schema_version"] if topology else None,
               "formal_v4_ready": bool(topology and topology["schema_version"] == SCHEMA_VERSION and not result["stale"]
                                       and topology["geometry_readiness"]["status"] == "ready"),
               "trace": trace, "prediction": evidence, "independent_review": result["evaluation"],
               "patient_routes_using_named_waits": published_wait_routes(topology, sample["rubric"])}
    archive(run / "audit.json", summary)
    print(result["case"], cli["status"], summary["formal_v4_ready"], trace["span_count"],
          len(evidence["prediction_calls"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    audit(args.run.resolve())
