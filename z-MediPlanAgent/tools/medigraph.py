"""Locate MediGraph assets in this checkout. Only the interpreter may be shared."""

import os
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
