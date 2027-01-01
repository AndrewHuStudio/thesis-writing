"""Share one verified frozen ranking between reads of a single ToolNode batch."""
from hashlib import sha256
from threading import Lock
from typing import NamedTuple

from langgraph.config import get_config

from infrastructure.data import fingerprint
from services import medigraph


class _Batch(NamedTuple):
    call: dict
    key: tuple
    ranking: dict


# The graph serializes lookup_access within a batch, but ToolNode can switch
# worker threads. A different concurrent job can evict this slot, never use it.
_slot: _Batch | None = None
_lock = Lock()


def _assets():
    """Detect changes to the inputs verified by the frozen entry between reads.

    This is a change detector only. Only expanded_mlp can authorize a ranking.
    If any file changes or cannot be identified, return to the original verifier.
    """
    project = medigraph.REPOSITORY / "m-MediGraph"
    frozen = project / "experiments/phase09-independent/frozen/20261207"
    files = (medigraph.ASSET, frozen / "run.json", frozen / "freeze.json", frozen / "MLP.pt",
             project / "training/predict_access.py", project / "training/data.py",
             project / "training/engine.py", project / "evaluation/relation_metrics.py",
             project / "models/relation.py", project / "data_processing/encode_nodes_p1.py",
             project / "data_processing/prior_rules_p1.py", project / "datasets/taxonomy.json",
             project / "datasets/features/node_features_index.json", project / "datasets/prior_graph/freeze.json")
    try:
        if any(path.resolve(strict=True) != path or path.stat().st_nlink != 1 for path in files):
            return None
        return (medigraph.ASSET_HASH, medigraph.ENTRY_SHA256, medigraph.RUN_HASH,
                *(sha256(path.read_bytes()).digest() for path in files))
    except (OSError, RuntimeError):
        return None


def ranking_for_batch(state, rooms):
    """Share scores only; each tool still checks its own room, actor and service windows."""
    global _slot
    prediction = state["prediction"]
    batch = state.get("research_batch")
    call = state.get("call")
    if not batch or not call:
        return medigraph.expanded_mlp(rooms, prediction)
    try:
        thread = get_config()["configurable"].get("thread_id")
    except RuntimeError:
        thread = None
    assets = _assets() if thread else None
    if not assets:
        return medigraph.expanded_mlp(rooms, prediction)
    key = (thread, state["turn"], fingerprint(prediction), assets)
    pending = any(item["name"] == "lookup_access" for item in batch["remaining"])
    with _lock:
        # The original call object is held across serial ToolNodes. A restored
        # checkpoint creates a new object, so even the same turn must reverify.
        if _slot and _slot.call is call and _slot.key == key:
            ranking = _slot.ranking
            if not pending:
                _slot = None
            return ranking
    ranking = medigraph.expanded_mlp(rooms, prediction)
    if pending and assets == _assets():
        with _lock:
            _slot = _Batch(call, key, ranking)
    return ranking
