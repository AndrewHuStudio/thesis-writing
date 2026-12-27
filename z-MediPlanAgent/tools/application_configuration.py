"""Only non-secret MediPlan application controls; leave Core settings unchanged."""
from pathlib import Path
import os
from dotenv import dotenv_values
from core.workspace import ROOT

KEYS = ("MEDIPLAN_ACCESS_MODEL", "MEDIPLAN_PREDICTION_RUN", "MEDIPLAN_GCN_RUN",
        "MEDIPLAN_PREDICTION_PYTHON", "MEDIPLAN_GCN_PYTHON", "MEDIPLAN_BUILDING_EXPERIMENT",
        "MEDIPLAN_HANDOFF_EXPERIMENT", "MEDIPLAN_ROOM_TARGETS", "MEDIPLAN_LAYOUT_SOLVER",
        "MEDIPLAN_ACCESS_PACKAGE", "MEDIPLAN_ACCESS_BUDGET")


def application_settings(path=None):
    files = (ROOT.parent / ".env", ROOT / ".env") if path is None else (Path(path),)
    result = {}
    for filename in files:
        if filename.is_file():
            result.update({k: v for k, v in dotenv_values(filename, encoding="utf-8-sig", interpolate=False).items()
                           if k in KEYS and v is not None})
    result.update({k: os.environ[k] for k in KEYS if k in os.environ})
    return result


def apply_settings(path=None):
    # Process-scoped; caller can still explicitly override a model in its request.
    result = application_settings(path)
    os.environ.update(result)
    return result
