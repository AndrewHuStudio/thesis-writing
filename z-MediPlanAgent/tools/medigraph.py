"""Locate MediGraph assets in this checkout. Only the interpreter may be shared."""

import os
import json
from core.tools import ToolError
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


def score_instances(topology, *, model="Frequency", budget=None, frozen_run=None):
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
