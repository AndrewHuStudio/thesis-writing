"""Expose frozen GCN suggestions for a published topology without writing design state."""

import json
import os
from pathlib import Path
import subprocess

from core.store import StaleState
from core.tools import REVISION, Tool, ToolError, object_schema
from tools.design_brief import BRIEF_KEY
from tools.spatial_topology import CONFIRMED, INSTANCE_SCHEMA_VERSIONS, TOPOLOGY_KEY


TOOL_NAME = "predict_topology_access"
REPO = Path(__file__).resolve().parents[2]
MODEL_DIR = REPO / "m-GCN模型"
PAGE_SIZE = 30


def score_instances(topology):
    python = Path(os.environ.get("MEDIPLAN_GCN_PYTHON", REPO / ".venv/gcn-win/Scripts/python.exe"))
    run_dir = Path(os.environ.get("MEDIPLAN_GCN_RUN", REPO / ".venv/gcn-runs/formal-20261207"))
    if not python.is_file() or not (run_dir / "freeze.json").is_file():
        raise ToolError("gcn_unavailable", "The local GCN environment or frozen weights are unavailable")
    try:
        result = subprocess.run(
            [str(python.resolve()), "-B", "-X", "utf8", "-m", "training.predict_access", str(run_dir.resolve())],
            input=json.dumps({"taxonomy_version": topology["taxonomy_version"], "spaces": topology["instances"]}),
            capture_output=True, encoding="utf-8", cwd=MODEL_DIR, timeout=60, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ToolError("gcn_inference_failed", "Local GCN inference failed. Record the failure and use design evidence.") from error


def screen_separation(candidates, topology, brief):
    instances = {item["id"]: item for item in topology["instances"]}
    separate_nodes = {frozenset((row["from_id"], row["to_id"])) for row in topology["relations"]
                      if row["kind"] == "separate"}
    separate_instances = {frozenset((row["from_id"], row["to_id"]))
                          for row in (topology.get("instance_plan") or {}).get("relations", ())
                          if row["kind"] == "separate"}
    rooms = {row["id"]: row["group_id"] for row in brief["rooms"]}
    membership = {item["id"]: {item["room_id"], rooms[item["room_id"]]} if item["room_id"] in rooms else set()
                  for item in topology["instances"]}
    separate_brief = [(row["from_id"], row["to_id"]) for row in brief["relationships"]
                      if row["relation"] == "separate" and row["status"] in CONFIRMED]
    accepted, blocked = [], []
    for candidate in candidates:
        a, b = candidate["from_id"], candidate["to_id"]
        node_pair = frozenset((instances[a]["node_id"], instances[b]["node_id"]))
        left, right = membership[a], membership[b]
        conflict = any(((start in left and end in right) or (end in left and start in right))
                       and not {start, end} <= (left & right) for start, end in separate_brief)
        if node_pair in separate_nodes or frozenset((a, b)) in separate_instances or conflict:
            blocked.append(candidate | {"blocked_by": "confirmed_brief_separation" if conflict else "topology_separation"})
        else:
            accepted.append(candidate)
    return accepted, blocked


def predict_access(args, store):
    state = store.describe([TOPOLOGY_KEY, BRIEF_KEY])
    revision, topology, stale = state[TOPOLOGY_KEY]
    brief_revision, brief, brief_stale = state[BRIEF_KEY]
    if not revision:
        raise ToolError("missing_topology", "Publish an initial topology to obtain stable space instance IDs")
    if args["revision"] != revision:
        raise StaleState(TOPOLOGY_KEY, revision)
    if stale or brief_stale or topology["brief_revision"] != brief_revision:
        raise ToolError("stale_artifact", "Reconcile the topology with the current formal brief before scoring")
    if topology["schema_version"] not in INSTANCE_SCHEMA_VERSIONS:
        raise ToolError("missing_instances", "Publish a current topology with stable space instances")
    if len(topology["instances"]) < 2:
        raise ToolError("insufficient_instances", "Scoring requires at least two resolved space instances")
    result = score_instances(topology)
    current = store.describe([TOPOLOGY_KEY, BRIEF_KEY])
    if any(current[key][0] != state[key][0] or current[key][2] for key in state):
        raise ToolError("stale_artifact", "The source changed during inference. Read the current topology before retrying")
    candidates, blocked = screen_separation(result.pop("candidates"), topology, brief)
    offset = args.get("offset", 0)
    page = candidates[offset:offset + PAGE_SIZE]
    return result | {
        "artifact": {"key": TOPOLOGY_KEY, "revision": revision}, "brief_revision": brief_revision,
        "unresolved_node_ids": [node["id"] for node in topology["nodes"] if node["quantity"] is None],
        "candidates": page, "candidate_count": len(candidates),
        "next_offset": offset + len(page) if offset + len(page) < len(candidates) else None,
        "blocked_count": len(blocked), "blocked_examples": blocked[:5],
        "review_scope": "Explicit separation screened. Review remaining hard constraints before proposing changes.",
    }


def predict_access_tool(store):
    return Tool(
        TOOL_NAME,
        "Score advisory direct-access candidates with the frozen local GCN for the current published topology "
        "revision. Endpoints are individual instance IDs. Explicit separation conflicts are withheld. "
        "Review hard constraints and project evidence before making any design changes. "
        "If unavailable, report the tool failure and continue with professional evidence where possible.",
        object_schema(revision=REVISION | {"minimum": 1}, offset=REVISION) | {"required": ["revision"]},
        lambda args: predict_access(args, store),
    )
