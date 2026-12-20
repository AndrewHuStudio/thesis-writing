"""Expose advisory frozen model predictions for versioned briefs and topologies."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from core.store import StaleState
from core.tools import REVISION, Tool, ToolError, object_schema
from tools.design_brief import BRIEF_KEY
from tools.spatial_topology import CONFIRMED, INSTANCE_SCHEMA_VERSIONS, TOPOLOGY_KEY, source_brief
from tools.topology_prediction_inputs import ROOM_SEMANTICS, brief_prediction_inputs


TOOL_NAME = "predict_topology_access"
REPO = Path(__file__).resolve().parents[2]
MODEL_DIR = REPO / "m-GCN模型"
FROZEN_RUN = MODEL_DIR / "experiments/phase09-independent/frozen/20261207"
MODELS = ("Frequency", "MLP", "GCN")
DEFAULT_MODEL = "Frequency"
PAGE_SIZE = 30
MAX_SPACES = 1024
PREDICTION_SCHEMA = object_schema(
    revision=REVISION | {"minimum": 1}, brief_revision=REVISION | {"minimum": 1}, room_semantics=ROOM_SEMANTICS,
    model={"enum": list(MODELS)}, budget={"type": "integer", "minimum": 1, "maximum": MAX_SPACES}, offset=REVISION,
) | {"required": [], "oneOf": [
    {"required": ["revision"], "not": {"anyOf": [{"required": [key]} for key in ("brief_revision", "room_semantics")]}},
    {"required": ["brief_revision"], "not": {"required": ["revision"]}},
]}


def score_instances(topology, *, model=DEFAULT_MODEL, budget=None, frozen_run=None):
    request = {"taxonomy_version": topology["taxonomy_version"], "spaces": topology["instances"]}
    return _score(request, model, frozen_run, budget)


# One interpreter and one torch import. Every instance set still uses the formal frozen
# predictor with its own ranking budget, asset checks and independent candidate pool.
_BATCH = """
import json, sys
from pathlib import Path
from training.predict_access import predict

results = [predict(Path(sys.argv[1]), item, model_name=sys.argv[2], budget=item['budget'])
           for item in json.load(sys.stdin)]
json.dump(results, sys.stdout, ensure_ascii=False, allow_nan=False)
"""


def score_batch(inputs, *, model, frozen_run):
    batch = [dict(taxonomy_version=t["taxonomy_version"], spaces=t["instances"], budget=n) for t, n in inputs]
    result = _score(batch, model, frozen_run, None)
    if not isinstance(result, list) or len(result) != len(batch):
        raise ToolError("prediction_failed", "Incomplete batch prediction")
    return result


def _score(request, model, frozen_run, budget):
    python = Path(os.environ.get("MEDIPLAN_PREDICTION_PYTHON") or os.environ.get("MEDIPLAN_GCN_PYTHON")
                  or REPO / ".venv/gcn-win/Scripts/python.exe")
    legacy_run = os.environ.get("MEDIPLAN_GCN_RUN") if model == "GCN" else None
    run_dir = Path(frozen_run or os.environ.get("MEDIPLAN_PREDICTION_RUN") or legacy_run or FROZEN_RUN)
    if not python.is_file() or not (run_dir / "freeze.json").is_file():
        raise ToolError("prediction_unavailable", f"The local environment or frozen weights for {model} are unavailable")
    command = [str(python.resolve()), "-B", "-X", "utf8"]
    if isinstance(request, list):
        command.extend(["-c", _BATCH, str(run_dir.resolve()), model])
    else:
        command.extend(["-m", "training.predict_access", str(run_dir.resolve()), "--model", model])
        if budget is not None:
            command.extend(("--budget", str(budget)))
    try:
        result = subprocess.run(
            command,
            input=json.dumps(request),
            capture_output=True, encoding="utf-8", cwd=MODEL_DIR, timeout=60, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ToolError("prediction_failed", f"The frozen {model} inference or integrity checks failed. "
                        "Continue using other design evidence or resolve the model environment.") from error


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


def prediction_receipt(args, store, *, frozen_run=None):
    state = store.describe([TOPOLOGY_KEY, BRIEF_KEY, "project"])
    revision, topology, stale = state[TOPOLOGY_KEY]
    brief_revision, brief, brief_stale = state[BRIEF_KEY]
    if "revision" in args:
        if not revision:
            raise ToolError("missing_topology", "Use the current brief_revision to score before initial publication")
        if args["revision"] != revision:
            raise StaleState(TOPOLOGY_KEY, revision)
        if stale or brief_stale or topology["brief_revision"] != brief_revision:
            raise ToolError("stale_artifact", "Reconcile the topology with the current formal brief before scoring")
        if topology["schema_version"] not in INSTANCE_SCHEMA_VERSIONS:
            raise ToolError("missing_instances", "Publish a current topology with stable space instances")
        artifact = {"key": TOPOLOGY_KEY, "revision": revision}
    else:
        brief = source_brief(lambda keys: {key: state[key][:2] for key in keys}, args["brief_revision"])
        if brief_stale:
            raise ToolError("stale_artifact", "Update the formal brief before scoring")
        previous = topology if revision and topology["schema_version"] in INSTANCE_SCHEMA_VERSIONS else None
        topology = brief_prediction_inputs(brief, args.get("room_semantics", []), previous)
        artifact = {"key": BRIEF_KEY, "revision": brief_revision}

    count = len(topology["instances"])
    if not 2 <= count <= MAX_SPACES:
        raise ToolError("invalid_instance_count" if count > MAX_SPACES else "insufficient_instances",
                        f"Scoring requires 2 to {MAX_SPACES} resolved space instances")
    budget = args.get("budget")
    if budget is not None and budget > count * (count - 1) // 2:
        raise ToolError("invalid_prediction_budget", "Candidate budget exceeds the number of instance pairs")
    options = {key: value for key, value in (("model", args.get("model")), ("budget", budget), ("frozen_run", frozen_run))
               if value is not None}
    result = score_instances(topology, **options)
    keys = [TOPOLOGY_KEY, BRIEF_KEY] + (["project"] if brief.get("project_revision") is not None else [])
    current = store.describe(keys)
    if any((current[key][0], current[key][2]) != (state[key][0], state[key][2]) for key in keys):
        raise ToolError("stale_artifact", "A source changed during inference. Read the current versions before retrying")
    raw = result["candidates"]
    candidates, blocked = screen_separation(raw, topology, brief)
    payload = {"artifact": artifact, "brief_revision": brief_revision, "topology_base_revision": revision,
               "taxonomy_version": topology["taxonomy_version"], "instances": topology["instances"]}
    return result | {"artifact": artifact, "brief_revision": brief_revision, "topology_base_revision": revision,
                     "input_sha256": sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                     "unresolved_node_ids": [row["id"] for row in topology["nodes"] if row["quantity"] is None],
                     "unclassified_room_ids": sorted({row["room_id"] for row in topology["instances"]
                                                      if row["room_id"] and row["semantics"]["type"] == "unknown"}),
                     "raw_candidates": raw, "candidates": candidates, "blocked_candidates": blocked}


def predict_access(args, store):
    result = prediction_receipt(args, store)
    result.pop("raw_candidates")
    candidates, blocked = result.pop("candidates"), result.pop("blocked_candidates")
    offset = args.get("offset", 0)
    page = candidates[offset:offset + PAGE_SIZE]
    return result | {
        "candidates": page, "candidate_count": len(candidates),
        "next_offset": offset + len(page) if offset + len(page) < len(candidates) else None,
        "blocked_count": len(blocked), "blocked_examples": blocked[:5],
        "review_scope": "Explicit separation screened. Review remaining hard constraints before proposing changes.",
    }


def predict_access_tool(store):
    return Tool(
        TOOL_NAME,
        "Optional direct-access candidates from frozen Frequency (default), MLP (optional) or GCN (research comparison). Pin the current "
        "published topology revision, or set brief_revision before publishing. In brief mode provide room_semantics "
        "using read_topology_taxonomy; unresolved fields remain unknown and unknown quantities are not instantiated. "
        "Endpoints are stable individual instance IDs. Explicit separation conflicts are withheld without backfilling. "
        "Review hard constraints and project evidence before making any design changes. "
        "If unavailable, report the tool failure and continue with professional evidence where possible.",
        PREDICTION_SCHEMA,
        lambda args: predict_access(args, store),
    )
