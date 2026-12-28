"""Read the local, non-executable Frequency counts. No external research tree is required."""
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

ASSET = Path(__file__).resolve().parent / "assets" / "frequency.json"
ASSET_HASH = "6d7c7f043de555ef1f8c3a4a6d97493074cd8e889f5a01f027178001da1d582f"
RUN_HASH = "a12e4e87cd93320a7deaa37913050bb1af3be2040933d0facf7fd9dac74f5a8b"
FIELDS = ("type", "level", "known", "scope", "functional_zone")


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


def predict(method, room_ids, spaces):
    if method != "Frequency":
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
    inputs = {key: tuple(row[k] for k in FIELDS) for key, row in declared.items()}
    model = Frequency(data)
    pairs = []
    for a, b in combinations(room_ids, 2):
        score, by_type, exact = model.score(inputs[a], inputs[b])
        pairs.append(dict(a=a, b=b, score=score, type_support=by_type, signature_support=exact))
    pairs.sort(key=lambda item: -item["score"])
    return dict(method=method, implementation="V2 Frequency from verified aggregate counts",
                **data["source"], asset_sha256=ASSET_HASH, relation="same_floor_direct_person_access",
                candidates=pairs, spaces=spaces)
