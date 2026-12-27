"""Application-layer access inference policy; all formal design routes share it.

The room-pair model is advice, not a geometric/permission authority. A disabled
request never imports torch or reads weights. Invalid or unavailable selections
are not silently substituted. A receipt stores the actual selection and input.
"""
from hashlib import sha256
import json
import os

from core.tools import ToolError

MODELS = ("Frequency", "MLP", "GCN")
CHOICES = ("none", *MODELS)
DEFAULT_MODEL = "Frequency"


def configured_model(model=None):
    model = os.environ.get("MEDIPLAN_ACCESS_MODEL", DEFAULT_MODEL) if model is None else model
    if model not in CHOICES:
        raise ToolError("model", f"Unsupported access model {model!r}; choose one of {CHOICES}")
    return model


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")).hexdigest()


def disabled(request, *, budget=None):
    spaces = request["spaces"]
    n = len(spaces)
    return dict(model="none", requested_model="none", status="disabled", candidates=[],
                nodes=n, scored_pairs=0, budget=0, requested_budget=budget,
                input_sha256=digest(request), feature_protocol=None)


def require_ready(receipt):
    """A deliberate disabled arm is valid; an inference failure is not."""
    if receipt.get("model") not in CHOICES:
        raise ToolError("prediction", "Missing or invalid explicit model in inference receipt")
    model = configured_model(receipt["model"])
    status = receipt.get("status")
    if model == "none" and status == "disabled" and not receipt.get("candidates"):
        return receipt
    if model in MODELS and status == "scored" and isinstance(receipt.get("candidates"), list):
        return receipt
    raise ToolError("prediction", f"Access model {model}: {status or 'missing receipt'}; "
                    "select none explicitly to proceed without inference.")


def physical_access(item):
    """Geometry-only external landscape or upper void is never an access node.
    An explicitly walkable courtyard/platform remains an access candidate.
    """
    return (item.get("walkable") is not False and item.get("physical_access") not in
            {"non_walkable","void","external_landscape","upper_void"})


def semantics(kind, *, zone="unknown", scope="unknown"):
    # Geometry from a completed plan is never a model input here.
    level = {"hall": "open_space", "corridor": "open_space", "vertical_core": "core_block"}.get(kind, "room")
    return dict(type=kind, known="unknown" if kind == "unknown" else "confirmed",
                scope=scope, functional_zone=zone, level=level)
