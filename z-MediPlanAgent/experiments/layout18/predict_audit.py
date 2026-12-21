"""Independent checks of split, release, Top-N weighting and issued access. Reads archives only."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
from zipfile import ZipFile

from core.workspace import ROOT
from experiments.layout18.predict import commissions
from tools.layout12.priors import SPLITS_SHA
from tools.layout17.topology import program
from tools.layout18.relations import (
    CACHE,
    RUN_SHA,
    assess,
    cache_path,
    digest,
    forces,
    predict,
    predict_local,
    projection,
    roster,
)
from tools.topology_gcn import FROZEN_RUN, MODEL_DIR, MODELS, score_instances


def _hash(path):
    return sha256(path.read_bytes()).hexdigest()


def data_audit():
    folder = MODEL_DIR / "experiments/phase09-independent"
    freeze = folder / "frozen/evaluation-freeze.json"
    report = folder / "analysis/summary.json"
    split = MODEL_DIR / "datasets/splits.json"
    choice = json.loads(freeze.read_bytes())
    summary = json.loads(report.read_bytes())
    d = json.loads(split.read_bytes())
    if _hash(split) != SPLITS_SHA or choice["split_sha256"] != SPLITS_SHA:
        raise ValueError("Wrong split")
    projects = d["source_groups"]
    sections = d["partitions"]
    groups = {}
    for k, ids in sections.items():
        if set(ids) != set(choice["partitions"][k]["sample_ids"]):
            raise ValueError("Different splits in independent evaluation")
        groups[k] = {p for p, plans in projects.items() if set(plans) & set(ids)}
        if set(ids) != {x for p in groups[k] for x in projects[p]}:
            raise ValueError("Mismatched sources")
    if len(set.union(*groups.values())) != sum(map(len, groups.values())):
        raise ValueError("Source leakage")
    if set(d["partitions"]["test"]) != {p["id"] for p in summary["manifest"]["layout"]}:
        raise ValueError("Summary contains non-held-out sources")
    for name, checksum in choice["frozen_files_sha256"].items():
        if _hash(freeze.parent / name) != checksum:
            raise ValueError(name)
    if _hash(FROZEN_RUN / "run.json") != RUN_SHA:
        raise ValueError("Unexpected inference weights")
    return {
        "split_sha256": SPLITS_SHA,
        "groups": {k: sorted(v) for k, v in groups.items()},
        "partitions": sections,
        "release_sha256": _hash(freeze),
        "checkpoints": choice["frozen_files_sha256"],
        "evaluation_sha256": _hash(report),
        "evaluation_seeds": choice["seeds"],
        "mean_N": {m: summary["means"][m]["budgets"]["1"] for m in MODELS},
        "code_sha256": {
            p.relative_to(MODEL_DIR).as_posix(): _hash(p)
            for p in (
                MODEL_DIR / "training/predict_access.py",
                MODEL_DIR / "data_processing/encode_nodes_p1.py",
                MODEL_DIR / "data_processing/prior_rules_p1.py",
                MODEL_DIR / "evaluation/relation_metrics.py",
                MODEL_DIR / "models/relation.py",
            )
        },
    }


def verify_cli():
    """Compare the actual deployed subprocess, using N directly, with batch output and tie handling."""
    c = program(commissions()["Medium"])
    topology = projection(c)
    output = {}
    for m in MODELS:
        raw = score_instances(topology, model=m, frozen_run=FROZEN_RUN)
        saved = json.loads(cache_path(topology, m).read_bytes())["data"]["result"]
        accepted = predict(c, m)
        pairs = accepted["pairs"] + accepted["blocked"]
        n = raw["budget"]
        boundary = accepted["cutoff"]
        slots = raw["cutoff_slots"]
        ties = raw["cutoff_tied_pairs"]
        response = [(e["from_id"], e["to_id"], e["logit"]) for e in raw["candidates"]]
        expected = [(e["from_id"], e["to_id"], e["logit"]) for e in saved["candidates"][:n]]
        if expected != response or sum(p["score"] == boundary for p in pairs) != ties:
            raise ValueError("Unexpected top-N boundary")
        if not all(p["weight"] == (slots / ties if p["score"] == boundary else 1.0) for p in pairs):
            raise ValueError("Tie handling mismatch")
        output[m] = {
            "cli_N": raw,
            "full_top_sha256": digest(saved),
            "all_ties_counted": ties,
            "weight": slots / ties,
            "mass": fsum(p["weight"] for p in pairs),
        }
    return output


def _metrics(receipt, plan):
    all_rows = receipt["pairs"] + receipt["blocked"]
    if not isclose(fsum(x["weight"] for x in all_rows), receipt["budget"], abs_tol=1e-6):
        raise ValueError("Fractional budget mismatch")
    direct = {
        tuple(sorted(d["spaces"])) for d in plan["doors"] if d["kind"] != "window" and d["clear_width"] > 0
    }
    totals = assess(receipt, plan)
    mass = fsum(p["weight"] for p in receipt["pairs"] if tuple(sorted((p["a"], p["b"]))) in direct)
    if not isclose(totals["weighted"]["direct"], mass, abs_tol=1e-6):
        raise ValueError("Wrong direct-access count")
    return {
        "input_sha256": receipt["input_sha256"],
        "inference_sha256": receipt["inference_sha256"],
        "budget": receipt["budget"],
        "blocked": Counter(p["reason"] for p in receipt["blocked"]),
        "retained_mass": round(fsum(p["weight"] for p in receipt["pairs"]), 6),
        "retained_edges": len(receipt["pairs"]),
        "direct_edges": totals["direct"],
        "weighted": totals["weighted"],
    }


def inspect_plan(result):
    c = program(result["request"])
    p = result["plan"]
    if not result["ok"] or result["issues"]:
        raise ValueError("Expected an issued plan")
    missing = set(roster(c)) - {r["id"] for r in p["rooms"]}
    if missing:
        raise ValueError(f"Missing {missing}")
    checks = {}
    for m in MODELS:
        receipt = predict(c, m)
        checks[m] = {
            "floor": _metrics(receipt, p),
            "clinics": {g: _metrics(predict_local(c, g, m), p) for g in c["departments"]},
            "forces": forces(receipt, c),
        }
    return {"plan_digest": p["digest"], "checks": checks}


def archive():
    old = {}
    with ZipFile(ROOT / "../docs/layout/layout17/evidence.zip") as z:
        hashes = json.loads(z.read("sha256.json"))
        for path in z.namelist():
            if path.startswith("layout17/confirmed/issued/") and path.endswith(".json"):
                content = z.read(path)
                if sha256(content).hexdigest() != hashes[path]:
                    raise ValueError(path)
                old[Path(path).stem] = inspect_plan(json.loads(content))
    return old


def validate_campaign(label):
    campaign = CACHE.parents[1] / label
    issued = {}
    output = {"study_sha256": _hash(campaign / "study.json"), "runs": {}, "issued": issued}
    for path in sorted((campaign / "runs").glob("*.json")):
        run = json.loads(path.read_bytes())
        pred = run.get("prediction", {})
        version = None
        if pred.get("global"):
            c = run["approved"]
            model = pred["global"]["model"]
            check = predict(c, model)
            local = {g: predict_local(c, g, model) for g in c["departments"]}
            if pred["global"] != check or pred["local"] != local:
                raise ValueError(f"Unexpected model receipt in {path.name}")
            version = check["version"]
        output["runs"][path.stem] = {"model": version, "keys": run["keys"], "config": run["config"]}
        for name in run["keys"]:
            result = json.loads((campaign / "issued" / f"{name}.json").read_bytes())
            issued[name] = inspect_plan(result)
            if version:
                check = result["model_check"]
                if check["version"] != version or check["global"] != assess(pred["global"], result["plan"]):
                    raise ValueError(f"Incorrect issued model audit in {name}")
                for g, r in pred["local"].items():
                    if check["local"][g] != assess(r, result["plan"]):
                        raise ValueError(f"Incorrect local audit in {name}, {g}")
            elif result.get("model_check"):
                raise ValueError("Unexpected model attribution")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign")
    args = parser.parse_args()
    if args.campaign:
        target = CACHE.parent / f"recheck-{args.campaign}.json"
        payload = validate_campaign(args.campaign)
    else:
        target = CACHE.parent / "audit.json"
        payload = {
            "release": data_audit(),
            "same_as_CLI": verify_cli(),
            "replay_without_prediction": archive(),
        }
    if target.exists():
        if json.loads(target.read_bytes()) != json.loads(json.dumps(payload)):
            raise ValueError("Recheck disagrees with prior evidence")
    else:
        with target.open("x", encoding="utf8") as f:
            json.dump(payload, f, ensure_ascii=False, allow_nan=False)
    print(target.name, _hash(target))


if __name__ == "__main__":
    main()
