"""Locate MediGraph assets in this checkout. Only the interpreter may be shared."""

import os
import json
from core.tools import ToolError
from tools.access_policy import configured_model, disabled, digest
from pathlib import Path
import subprocess

from core.workspace import ROOT


REPO = ROOT.parent
MODEL_DIR = REPO / "m-MediGraph"
DATASETS = MODEL_DIR / "datasets"
TAXONOMY_PATH = DATASETS / "taxonomy.json"
FROZEN_RUN = MODEL_DIR / "experiments/phase09-independent/frozen/20261207"


def prediction_python():
    override = os.environ.get("MEDIPLAN_PREDICTION_PYTHON") or os.environ.get("MEDIPLAN_GCN_PYTHON")
    if override:
        return Path(override).resolve()
    relative = Path(".venv/gcn-win/Scripts/python.exe")
    local = REPO / relative
    if local.is_file() or not (REPO / ".git").is_file():
        return local
    # Linked worktrees do not check out the ignored virtual environment.
    try:
        common = subprocess.check_output(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=REPO, stderr=subprocess.DEVNULL, encoding="utf8", timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return local
    return Path(common.strip()).parent / relative


def prediction_run(model, frozen_run=None):
    legacy = os.environ.get("MEDIPLAN_GCN_RUN") if model == "GCN" else None
    return Path(frozen_run or os.environ.get("MEDIPLAN_PREDICTION_RUN") or legacy or FROZEN_RUN)


def configured_package():
    package = os.environ.get("MEDIPLAN_ACCESS_PACKAGE", "legacy-74/1")
    if package not in ("legacy-74/1", "hierarchical-165-47/1", "query-path-153-47-12/1"):
        raise ToolError("prediction_package", f"Unknown prediction package {package!r}")
    return package


def score_instances(topology, *, model=None, budget=None, frozen_run=None):
    model = configured_model(model)
    from tools.access_policy import physical_access
    spaces = sorted((e for e in topology["instances"] if physical_access(e)), key=lambda e: e["id"])
    if model != "none" and configured_package() in ("hierarchical-165-47/1", "query-path-153-47-12/1"):
        # Explicit input allowlist, including design names only; never transmit actual
        # boxes/openings/observed relations or coordinates from finished plans.
        spaces = [{"id":e["id"],"name":e.get("name"),"semantics":{k:e["semantics"][k] for k in
                   ("type","level","scope","known","functional_zone")}} for e in spaces]
    request = {"taxonomy_version": topology["taxonomy_version"], "spaces": spaces}
    if model == "none":
        return disabled(request, budget=budget)
    package = configured_package()
    if budget is None and os.environ.get("MEDIPLAN_ACCESS_BUDGET"):
        try:
            budget = int(os.environ["MEDIPLAN_ACCESS_BUDGET"])
        except ValueError as exc:
            raise ToolError("prediction_budget", "Prediction budget must be a positive integer") from exc
        if budget < 1:
            raise ToolError("prediction_budget", "Prediction budget must be positive")
    if package in ("hierarchical-165-47/1", "query-path-153-47-12/1"):
        if frozen_run is not None or os.environ.get("MEDIPLAN_PREDICTION_RUN") or model=="GCN" and os.environ.get("MEDIPLAN_GCN_RUN"):
            raise ToolError("prediction_package", "Explicit legacy run conflicts with hierarchical package")
        if package == "query-path-153-47-12/1" and model != "GCN":
            raise ToolError("prediction_package", "QueryPath research package requires explicit GCN; no fallback")
        if package == "query-path-153-47-12/1" and budget is not None and budget!=min(4*len(spaces),len(spaces)*(len(spaces)-1)//2):
            raise ToolError("prediction_budget", "QueryPath research package requires the verified 4N budget; no fallback")
        result = _hierarchical(request, model, budget, package=package)
    else:
        result = _score(request, model, frozen_run, budget)
    if not isinstance(result, dict) or result.get("model") != model or not isinstance(result.get("candidates"), list):
        raise ToolError("prediction_failed", "Inference receipt does not match the selected model")
    return result | dict(requested_model=model, status="scored", requested_budget=budget,
                         input_sha256=digest(request), feature_protocol=package)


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


def _hierarchical(request, model, budget, *, package="hierarchical-165-47/1"):
    python = prediction_python()
    if not python.is_file():
        raise ToolError("prediction_unavailable", "The local hierarchy inference environment is unavailable")
    cmd = [str(python.resolve()), "-B", "-X", "utf8", "-m", ("training.predict_query_path" if package=="query-path-153-47-12/1" else "training.predict_hierarchical"), "--model", model]
    if budget is not None:
        cmd += ["--budget", str(budget)]
    try:
        result = subprocess.run(cmd, input=json.dumps(request), capture_output=True, encoding="utf8",
                                cwd=MODEL_DIR, timeout=180, check=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ToolError("prediction_failed", f"{package} {model} failed integrity or inference; no fallback used") from exc


def _score(request, model, frozen_run, budget):
    python = prediction_python()
    run_dir = prediction_run(model, frozen_run)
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
