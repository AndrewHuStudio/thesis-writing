"""One candidate contract for the frozen MediGraph predictors and the verified frequency baseline."""
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
import math
import os
from pathlib import Path
import subprocess
import sys

ASSET = Path(__file__).resolve().parent / "assets" / "frequency.json"
ASSET_HASH = "6d7c7f043de555ef1f8c3a4a6d97493074cd8e889f5a01f027178001da1d582f"
RUN_HASH = "a12e4e87cd93320a7deaa37913050bb1af3be2040933d0facf7fd9dac74f5a8b"
FIELDS = ("type", "level", "known", "scope", "functional_zone")
REPOSITORY = Path(__file__).resolve().parents[2]
ENTRY_SHA256 = "a08457b0c6422d2098beba81cde7b379b0fe905945f8bb319931390e433e2bae"
PREFERRED = "MLP"
METHODS = (PREFERRED, "GCN", "Frequency")
RELATION = "same_floor_direct_person_access"
SCORE_MEANINGS = {"MLP": "ranking_logit", "GCN": "ranking_logit", "Frequency": "smoothed_frequency"}


class PredictionError(ValueError):
    def __init__(self, code, **detail):
        super().__init__(code)
        self.detail = detail


def read_verified(path):
    try:
        if path.resolve(strict=True) != path or path.stat().st_nlink != 1:
            raise PredictionError("asset_path")
        content = path.read_bytes()
    except (OSError, RuntimeError) as exc:
        raise PredictionError("asset_unavailable") from exc
    if sha256(content).hexdigest() != ASSET_HASH:
        raise PredictionError("asset_mismatch")
    data = json.loads(content)
    if data["format"] != "frequency-counts/1" or data["source"]["run_sha256"] != RUN_HASH:
        raise PredictionError("source_mismatch")
    return data


def load_assets():
    return read_verified(ASSET)


def taxonomy():
    return load_assets()["fields"]


class Frequency:
    """Roll up exact semantic pairs into type counts and the global base rate."""
    def __init__(self, data):
        self.total = self.positive = 0
        self.count, self.hits = Counter(), Counter()
        self.strength = data["strength"]
        signatures = [tuple(row) for row in data["signatures"]]
        for i, j, total, positive in data["counts"]:
            self.total += total
            self.positive += positive
            for key in self.keys(signatures[i], signatures[j]):
                self.count[key] += total
                self.hits[key] += positive
        if self.total != data["source"]["training_pairs"]:
            raise PredictionError("training_domain_mismatch")

    @staticmethod
    def keys(a, b):
        return tuple(sorted((a[0], b[0]))), tuple(sorted((a, b)))

    def score(self, a, b):
        p = (self.positive + 1) / (self.total + 2)
        coarse, full = self.keys(a, b)
        for key in (coarse, full):
            p = (self.hits[key] + self.strength * p) / (self.count[key] + self.strength)
        return p, self.count[coarse], self.count[full]


def _frozen(method, spaces, data, *, budget=None):
    """Isolate Torch and its imports from V2. Never pass the operator's key to the worker."""
    project = REPOSITORY / "m-MediGraph"
    # The local macOS research environment already contains CPU Torch.
    python = Path(sys.executable) if sys.platform == "darwin" else REPOSITORY / ".venv/gcn-win/Scripts/python.exe"
    entry = project / "training/predict_access.py"
    directory = project / "experiments/phase09-independent/frozen/20261207"
    if not python.is_file() or not entry.is_file():
        raise PredictionError("model_unavailable", method=method)
    request = dict(taxonomy_version=data["source"]["taxonomy_version"], spaces=[
        dict(id=row["id"], semantics={key: row[key] for key in FIELDS}) for row in spaces])
    try:
        if (entry.resolve() != entry or sha256(entry.read_bytes()).hexdigest() != ENTRY_SHA256
                or sha256((directory / "run.json").read_bytes()).hexdigest() != RUN_HASH):
            raise PredictionError("model_mismatch", method=method)
        run = json.loads((directory / "run.json").read_bytes())
        model = run["models"][method]
        # The research entry independently verifies its implementation, vocabulary, prior and weights.
        command = "import sys;sys.path.insert(0,'.');from training.predict_access import main;main()"
        env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "TMP", "TEMP", "LOCALAPPDATA",
                                                "USERPROFILE", "SystemDrive") if key in os.environ}
        options = [] if budget is None else ["--budget", str(budget)]
        result = subprocess.run([str(python), "-I", "-B", "-X", "utf8", "-c", command, str(directory),
                                 "--model", method, *options], input=json.dumps(request).encode(), cwd=project,
                                capture_output=True, timeout=120, env=env)
        if result.returncode:
            raise PredictionError("inference_failed", method=method)
        raw = json.loads(result.stdout)
        if (raw["model"] != method or raw["checkpoint_sha256"] != model["checkpoint_sha256"]
                or raw["epoch"] != model["best_epoch"] or raw["freeze_run_sha256"] != RUN_HASH
                or raw["taxonomy_version"] != request["taxonomy_version"]
                or raw["split_sha256"] != run["split_sha256"] or raw["seed"] != run["seed"]
                or raw["nodes"] != len(spaces) or raw["scored_pairs"] != math.comb(len(spaces), 2)
                or (budget is not None and raw["budget"] != budget)
                or len(raw["candidates"]) != raw["budget"] or not raw["candidates"]):
            raise PredictionError("model_mismatch", method=method)
        ids = {row["id"] for row in spaces}
        pairs, seen = [], set()
        for item in raw["candidates"]:
            a, b, score = item["from_id"], item["to_id"], item["logit"]
            key = frozenset((a, b))
            if (item["relation"] != "access" or len(key) != 2 or not key <= ids or key in seen
                    or type(score) not in (float, int) or not math.isfinite(score)):
                raise PredictionError("invalid_prediction", method=method)
            seen.add(key)
            pairs.append(dict(a=a, b=b, score=score))
        return dict(method=method, implementation="MediGraph frozen predict_access", run_sha256=RUN_HASH,
                    score_meaning=SCORE_MEANINGS[method], relation=RELATION, spaces=spaces, candidates=pairs,
                    **{k: raw[k] for k in ("checkpoint_sha256", "epoch", "split_sha256", "seed",
                                           "taxonomy_version", "prior_version", "scored_pairs", "budget", "selection",
                                           "cutoff_tied_pairs", "cutoff_slots")})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PredictionError("model_unavailable", method=method) from exc
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise PredictionError("invalid_prediction", method=method) from exc


def predict(method, room_ids, spaces, *, budget=None):
    if method not in METHODS:
        raise PredictionError("model_unavailable", method=method)
    declared = {row["id"]: row for row in spaces}
    if len(declared) != len(spaces) or set(room_ids) != set(declared) or len(room_ids) != len(spaces):
        raise PredictionError("space_mismatch", missing=sorted(set(room_ids) - declared.keys()),
                              extra=sorted(declared.keys() - set(room_ids)))
    data = load_assets()
    codes = data["fields"]
    for i, space in enumerate(spaces):
        for key in FIELDS:
            if space.get(key) not in codes[key]:
                raise PredictionError("invalid_semantics", path=f"spaces[{i}].{key}",
                                      room=space["id"], allowed=list(codes[key]))
    if method != "Frequency":
        return _frozen(method, spaces, data, budget=budget)
    inputs = {key: tuple(row[k] for k in FIELDS) for key, row in declared.items()}
    model = Frequency(data)
    pairs = []
    for a, b in combinations(room_ids, 2):
        score, by_type, exact = model.score(inputs[a], inputs[b])
        pairs.append(dict(a=a, b=b, score=score, type_support=by_type, signature_support=exact))
    pairs.sort(key=lambda item: -item["score"])
    return dict(method=method, implementation="V2 Frequency from verified aggregate counts",
                **data["source"], asset_sha256=ASSET_HASH, relation=RELATION, score_meaning=SCORE_MEANINGS[method],
                candidates=pairs, spaces=spaces)


def predictions(data):
    """Expose only access rankings, preserving the distinction between logits and frequencies."""
    from infrastructure.data import require

    method = data.get("method")
    require(method in METHODS and data.get("relation") == RELATION
            and data.get("score_meaning") == SCORE_MEANINGS[method]
            and isinstance(data.get("candidates"), list), "disclosure_denied")
    fields = {"a", "b", "score"}
    if method == "Frequency":
        fields.update(("type_support", "signature_support"))
    for row in data["candidates"]:
        require(type(row) is dict and row.keys() == fields and type(row["score"]) in (int, float)
                and math.isfinite(row["score"]) and all(type(row[k]) is str and row[k] for k in ("a", "b")),
                "disclosure_denied")
        if method == "Frequency":
            require(0 <= row["score"] <= 1 and all(type(row[k]) is int and row[k] >= 0
                                                  for k in ("type_support", "signature_support")),
                    "disclosure_denied")
    return {key: data[key] for key in ("method", "relation", "score_meaning", "candidates", "brief_version")
            if key in data}


def expanded_mlp(room_ids, prediction):
    """Replay the same frozen MLP ranking, extending only the research CLI's global budget."""
    if prediction.get("method") != "MLP":
        raise PredictionError("model_mismatch")
    budget = min(1024, math.comb(len(room_ids), 2))
    full = predict("MLP", room_ids, prediction["spaces"], budget=budget)
    identity = ("run_sha256", "checkpoint_sha256", "seed", "epoch", "taxonomy_version",
                "scored_pairs", "relation", "score_meaning")
    if (any(full[key] != prediction.get(key) for key in identity)
            or full["candidates"][:prediction["budget"]] != prediction["candidates"]):
        raise PredictionError("model_mismatch")
    return full
