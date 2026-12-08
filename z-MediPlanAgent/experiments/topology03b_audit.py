"""Reconcile Topology 03-B outputs and the archived LangSmith run trees."""

import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path
from statistics import median
import sys
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langsmith import Client

from core.observability import settings
from experiments.phase09_topology import archive, digest, read


MEASURES = ("function", "hard", "professional", "entry", "flows", "instance")


def candidate_agreement(packet, rubric):
    helpful = {frozenset(pair) for pair in rubric["access"] + rubric["relations"]}
    helpful.update(frozenset(pair) for _, _, route, _ in rubric["flows"] for pair in pairwise(route))
    discouraged = {frozenset(pair) for pair in rubric["professional_avoid"]}
    result = {"rubric_supported": 0, "rubric_discouraged": 0, "other": 0}
    for pair in packet["candidates"]:
        # Candidate input has only formal brief rooms with stable brief:room:sequence IDs.
        rooms = frozenset(pair[key].split(":")[1] for key in ("from_id", "to_id"))
        label = "rubric_supported" if rooms in helpful else "rubric_discouraged" if rooms in discouraged else "other"
        result[label] += 1
    return result | {"raw": len(packet["raw_candidates"]), "blocked": len(packet["blocked_candidates"])}


async def inspect_trace(client, pointer):
    response = await client.traces.list_runs(pointer["id"], project_id=pointer["project_id"],
                                             selects=["ID", "NAME", "RUN_TYPE", "PARENT_RUN_IDS", "METADATA",
                                                      "TRACE_ID", "INPUTS", "OUTPUTS"])
    index = {str(span.id): span for span in response.items or []}
    root = index[pointer["id"]]
    names = Counter(span.name for span in index.values())
    types = Counter(span.run_type for span in index.values())
    expected = {key: pointer[key] for key in ("experiment_id", "case_id", "prediction_method",
                "language_model", "run_number")}
    roles = Counter((span.metadata or {}).get("agent", "unknown") for span in index.values()
                    if str(span.run_type).lower() == "llm")
    review = [span.metadata for span in index.values() if span.name == "topology03b_independent_review"]
    redacted = all(not span.inputs and not (set(span.outputs or {}) - {"usage_metadata"}) for span in index.values())
    return {"span_count": len(index), "names": dict(names), "types": dict(types), "llm_roles": dict(roles),
            "root_metadata_matches": all((root.metadata or {}).get(key) == val for key, val in expected.items()),
            "verified_project_id": pointer["project_id"],
            "parent_links_intact": not root.parent_run_ids and all(
                str(span.trace_id) == pointer["id"] and span.parent_run_ids and
                str(span.parent_run_ids[0]) == pointer["id"] and all(str(key) in index for key in span.parent_run_ids)
                for span in index.values() if span.id != root.id),
            "payloads_hidden": redacted, "review_metadata": review}


def collect(folder, entry, cloud):
    case, arm, repeat = entry
    path = folder / case / arm / f"run-{repeat:02d}"
    identity = {"case": case, "arm": arm, "repeat": repeat, "path": path.relative_to(folder).as_posix()}
    if not (path / "result.json").is_file():
        return identity | {"state": "runner_error"}
    result = read(path / "result.json")
    review = read(path / "evaluation.json")
    pointer = read(path / "trace.json")
    plan = (result["final_topology"] or {}).get("instance_plan") or {}
    actual_edges = {frozenset((item["from_id"], item["to_id"]))
                    for item in plan.get("relations", []) if item["kind"] == "access"}
    packet = read(folder / case / "predictions.json")[arm]
    predicted_edges = {frozenset((item["from_id"], item["to_id"])) for item in packet["candidates"]}
    if digest(path / "events.jsonl") != result["events_sha256"]:
        raise ValueError(f"Tool events changed: {path}")
    row = identity | {key: result[key] for key in (
        "state", "stop_reason", "version", "stale", "elapsed_seconds", "prediction_seconds", "tool_calls",
        "tokens", "model_calls", "model_calls_with_usage", "delegations", "exceptions",
        "prediction_before_initial_publication", "prediction_reads", "publications")}
    row |= {"checks": {key: [review[key]["passed"], review[key]["total"]] for key in MEASURES},
            "geometry": review["geometry"]["status"], "geometry_blockers": review["geometry"]["blockers"],
            "professional_geometry_ready": review["professional_geometry_ready"],
            "candidate_count": len(predicted_edges), "candidate_overlap_with_final": len(predicted_edges & actual_edges),
            "candidate_agreement": candidate_agreement(packet, read(folder / case / "rubric.json")),
            "instance_edges": len(actual_edges), "trace_id": pointer["id"],
            "trace_url": read(path / "trace-url.json")["url"] if (path / "trace-url.json").is_file() else None}
    if cloud:
        for attempt in range(3):
            try:
                audit = asyncio.run(inspect_trace(cloud, pointer))
                expected = {"checks": row["checks"], "geometry_status": row["geometry"],
                            "professional_geometry_ready": row["professional_geometry_ready"],
                            "task_status": row["state"], "tool_calls": row["tool_calls"], "tokens": row["tokens"]}
                audit["review_matches_local"] = len(audit["review_metadata"]) == 1 and all(
                    audit["review_metadata"][0].get(key) == value for key, value in expected.items())
                row["trace_audit"] = audit
                break
            except Exception as error:
                if attempt == 2:
                    row["trace_audit_error"] = f"{type(error).__name__}: {error}"
                else:
                    sleep(attempt + 1)
    return row


def aggregate(rows):
    completed = [row for row in rows if "checks" in row]
    full = {key: sum(row["checks"][key][0] == row["checks"][key][1] for row in completed) for key in MEASURES}
    totals = {key: [sum(row["checks"][key][index] for row in completed) for index in (0, 1)] for key in MEASURES}
    return {"attempts": len(rows), "status": dict(Counter(row["state"] for row in rows)),
            "geometry_ready": sum(row["geometry"] == "ready" for row in completed),
            "professional_geometry_ready": sum(row["professional_geometry_ready"] for row in completed),
            "controlled_packet_read": sum(row["prediction_before_initial_publication"] for row in completed),
            "full_checks": full, "total_checks": totals,
            "median_elapsed_seconds": median(row["elapsed_seconds"] for row in completed) if completed else None,
            "median_tool_calls": median(row["tool_calls"] for row in completed) if completed else None,
            "median_total_tokens": median(row["tokens"]["total_tokens"] for row in completed)
            if completed and all(row["model_calls"] == row["model_calls_with_usage"] and
                                 "total_tokens" in row["tokens"] for row in completed) else None}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--verify-langsmith", action="store_true")
    cli.add_argument("--supplemental", nargs=3, action="append", default=[], metavar=("CASE", "ARM", "REPEAT"))
    args = cli.parse_args()
    protocol = read(args.folder / "protocol.json")
    cfg = settings()
    cloud = Client(api_key=cfg["LANGSMITH_API_KEY"], api_url=cfg.get("LANGSMITH_ENDPOINT"),
                   workspace_id=cfg.get("LANGSMITH_WORKSPACE_ID"), timeout_ms=15_000) if args.verify_langsmith else None
    supplemental = [(case, arm, int(repeat)) for case, arm, repeat in args.supplemental]
    if len(set(supplemental)) != len(supplemental) or set(supplemental) & set(map(tuple, protocol["schedule"])):
        cli.error("Supplemental runs must have distinct identifiers outside the planned schedule")
    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = list(pool.map(lambda row: collect(args.folder, row, cloud), protocol["schedule"]))
        extra_runs = list(pool.map(lambda row: collect(args.folder, row, cloud), supplemental))
    arms = {arm: aggregate([row for row in runs if row["arm"] == arm]) for arm in protocol["arms"]}
    archive(args.output, {"experiment": protocol["experiment"], "groups": arms, "runs": runs,
                         "supplemental_runs": extra_runs})


if __name__ == "__main__":
    main()
