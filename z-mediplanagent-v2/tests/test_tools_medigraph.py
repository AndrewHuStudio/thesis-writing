"""Runtime tests use only the V2 aggregate. Source comparison takes an explicit research root."""
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from services import medigraph
from services.medigraph import Frequency, load_assets, predict, PredictionError

FROZEN = "a12e4e87cd93320a7deaa37913050bb1af3be2040933d0facf7fd9dac74f5a8b"
FIELDS = ("type", "level", "known", "scope", "functional_zone")


def semantics():
    base = dict(known="confirmed", scope="outpatient")
    return [dict(base, id="r", type="consultation", level="room", functional_zone="Z02"),
            dict(base, id="l", type="hall", level="open_space", functional_zone="Z01")]


def research_evidence(root, partition):
    """Explicit acceptance only. Verify pure JSON before using any training or validation row."""
    def verified(path, digest):
        if path.resolve() != path:
            raise ValueError("unexpected source path")
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError("unverified source")
        return data

    run = json.loads(verified(root / "experiments/phase09-independent/frozen/20261207/run.json", FROZEN))
    chosen = set(run["partitions"][partition]["sample_ids"])

    def asset(name):
        return verified(root / "datasets" / name, run["assets_sha256"][name])

    def rows(name):
        return (row for row in map(json.loads, asset(name).splitlines()) if row["sample_id"] in chosen)

    # 05-A supervision counts unknown pairs only if an explicitly reviewed area covers both.
    signatures = {(r["sample_id"], r["space_id"]): tuple(r[k] for k in FIELDS)
                  for r in rows("space_semantics.jsonl")}
    scope = {row["sample_id"]: row["areas"] for row in rows("access_review/supervision_scope.jsonl")}
    pairs = []
    for row in rows("access_review/direct_access.jsonl"):
        plan = row["sample_id"]
        positive = {tuple(sorted(edge)) for edge in row["access"]}
        covered = {edge for area in scope[plan] for edge in combinations(sorted(area["space_ids"]), 2)}
        for a, b in positive | covered:
            pairs.append((signatures[plan, a], signatures[plan, b], (a, b) in positive))
    return run, json.loads(asset("taxonomy.json")), pairs


def derive_aggregate(root):
    run, taxonomy, pairs = research_evidence(root, "train")
    signatures = sorted({signature for a, b, _ in pairs for signature in (a, b)})
    index = {value: i for i, value in enumerate(signatures)}
    count, hits = Counter(), Counter()
    for a, b, label in pairs:
        pair = tuple(sorted((index[a], index[b])))
        count[pair] += 1
        hits[pair] += label
    training = run["partitions"]["train"]
    if (len(pairs) != training["supervised_pairs"] or sum(hits.values()) != 8463
            or set(training["sample_ids"]) & set(run["partitions"]["val"]["sample_ids"])):
        raise ValueError("unexpected training population")
    source = dict(run_sha256=FROZEN, split_sha256=run["split_sha256"], seed=run["seed"],
                  taxonomy_version=taxonomy["version"], training_plans=len(training["sample_ids"]),
                  training_pairs=len(pairs))
    fields = {key: taxonomy[taxonomy["semantic_fields"][key]["vocabulary"]] for key in FIELDS}
    return dict(format="frequency-counts/1", source=source, fields=fields,
                strength=run["models"]["Frequency"]["config"]["frequency_strength"],
                signatures=list(map(list, signatures)),
                counts=[[i, j, count[i, j], hits[i, j]] for i, j in sorted(count)])


def verify_research(root):
    """Check the installed aggregate and every supervised validation pair, without refitting."""
    packaged = load_assets()
    if derive_aggregate(root) != packaged:
        raise ValueError("aggregate differs from audited train split")
    model = Frequency(packaged)
    run, _, pairs = research_evidence(root, "val")
    loss = []
    for x, y, label in pairs:
        score, *_ = model.score(x, y)
        loss.append(-math.log(score if label else 1 - score))
    observed = math.fsum(loss) / len(loss)
    expected = run["models"]["Frequency"]["history"][0]["val_bce"]
    if len(loss) != 1784 or abs(observed - expected) > 1e-7:
        raise ValueError("independent held-out BCE mismatch")
    return dict(validation_pairs=len(loss), bce=observed, frozen=expected,
                absolute_difference=abs(observed - expected))


class FrozenEvidence(unittest.TestCase):
    def test_training_pair_domain_and_aggregate_only(self):
        data = load_assets()
        self.assertEqual(set(data), {"format", "source", "fields", "signatures", "strength", "counts"})
        self.assertEqual(data["source"]["run_sha256"], FROZEN)
        self.assertEqual(data["source"]["training_plans"], 88)
        self.assertEqual(set(data["fields"]), set(FIELDS))
        model = Frequency(data)
        self.assertEqual((model.positive, model.total), (8463, 16421))
        self.assertTrue(all(0 <= i <= j < len(data["signatures"]) and 0 <= hit <= n
                            for i, j, n, hit in data["counts"]))

    def test_missing_or_modified_data_is_refused(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="test_tools_asset_") as d:
            path = Path(d) / "frequency.json"
            with self.assertRaisesRegex(PredictionError, "asset_unavailable"):
                medigraph.read_verified(path)
            modified = load_assets()
            modified["counts"][0][2] += 1
            path.write_text(json.dumps(modified), encoding="utf-8")
            with self.assertRaisesRegex(PredictionError, "asset_mismatch"):
                medigraph.read_verified(path)

    def test_change_in_program_and_invalid_inputs(self):
        args = semantics()
        first = predict("Frequency", ["r", "l"], args)
        pair = first["candidates"][0]
        self.assertEqual(pair["a"], "r")
        self.assertNotIn("actors", pair)
        self.assertEqual((pair["type_support"], pair["signature_support"]), (213, 19))
        self.assertAlmostEqual(pair["score"], 0.8577932271024579)
        args[1].update(type="corridor", functional_zone="Z14", id="c")
        second = predict("Frequency", ["r", "c"], args)
        self.assertEqual(second["candidates"][0]["b"], "c")
        self.assertAlmostEqual(second["candidates"][0]["score"], 0.9429864078061906)
        self.assertNotEqual(pair["score"], second["candidates"][0]["score"])
        for method, ids, error in (("unknown", ["r", "c"], "model_unavailable"),
                                   ("Frequency", ["r", "l"], "space_mismatch")):
            with self.assertRaisesRegex(PredictionError, error):
                predict(method, ids, args)
        args[0]["scope"] = "wrong"
        with self.assertRaisesRegex(PredictionError, "invalid_semantics"):
            predict("Frequency", ["r", "c"], args)

    def test_frozen_neural_models_use_room_ids_and_ranking_logits(self):
        from services.medigraph import predictions
        for method, epoch in (("MLP", 3), ("GCN", 5)):
            with self.subTest(method=method):
                result = predict(method, ["r", "l"], semantics())
                self.assertEqual((result["method"], result["epoch"]), (method, epoch))
                self.assertEqual(result["run_sha256"], FROZEN)
                self.assertEqual(result["score_meaning"], "ranking_logit")
                pair, = result["candidates"]
                self.assertEqual({pair["a"], pair["b"]}, {"r", "l"})
                self.assertNotIn("type_support", pair)
                if method == "MLP":
                    self.assertAlmostEqual(pair["score"], 5.437906265258789, places=5)
                outbound = predictions(result | {"brief_version": 1, "brief_digest": "c"*64})
                self.assertEqual(outbound["score_meaning"], "ranking_logit")
                self.assertNotIn("checkpoint_sha256", outbound)
                self.assertNotIn("spaces", outbound)

    def test_prediction_disclosure_rejects_mislabelled_or_nonfinite_scores(self):
        from infrastructure.data import Denied
        from services.medigraph import predictions
        data = predict("Frequency", ["r", "l"], semantics()) | {"brief_version": 1}
        for invalid in (data | {"method": "MLP"}, data | {"score_meaning": "ranking_logit"},
                        data | {"candidates": [data["candidates"][0] | {"score": math.inf}]},
                        data | {"candidates": [data["candidates"][0] | {"score": 4.0}]}):
            with self.assertRaisesRegex(Denied, "disclosure_denied"):
                predictions(invalid)
