"""Run from this directory with the repository's gcn-win environment and -B."""
import argparse
import sys
import tempfile
import unittest

import design_graph as dg
from design_graph import HERE, ROOT, read, write, sha, torch
import brief_graph
from evidence import audit, put
from fit_study import stage
from measurement import measure
from replay_study import replay
from comparison import compare
from brief_probe import probe


def tests():
    """Use the existing training and data tests without writing outside the experiment."""
    tempfile.tempdir = str(HERE)
    counts = {}
    for key, directory in (("study", HERE), ("training", ROOT/"tests"),
                           ("data", ROOT/"data_processing")):
        sys.path.insert(0, str(directory))
        suite = unittest.TestLoader().discover(str(directory), pattern="test_*.py")
        run = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
        if not run.wasSuccessful() or run.testsRun == 0:
            raise RuntimeError(f"Failing or missing tests: {key}")
        counts[key] = dict(tests=run.testsRun, skipped=len(run.skipped))
    print("TESTS", counts, flush=True)


def verify_sources():
    receipt = read(HERE/"checkpoint-01.json")
    assert all(sha(ROOT/p) == digest for p, digest in receipt["hashes"].items())
    sample = read(ROOT/"datasets/manifest.json")["samples"]
    assert len(sample) == 110
    checks = read(HERE/"checkpoint-07.json")
    for name, h in checks["nearby_jpg_sha"].items():
        assert sha(ROOT.parent/"b-任务书"/name) == h
        ids = [v["sample_id"] for v in sample if v["files"]["image"]["sha256"] == h]
        assert ids == checks["exact_manifest_image_matches"][name]
    brief_graph.main(check=True)


def run(out, check):
    if not check:
        out.mkdir()
    verify_sources()
    audit(out, check)
    if not check:
        stage(out, True)
    pilot = measure(out, "pilot", check)
    expand = pilot["decision"]["expand"]
    if not check:
        stage(out, False, expand)
    if expand:
        measure(out, "full", check)
    measure(out, "baseline", check)
    compare(out, check)
    design = probe(out, check)
    replay_result = replay(out, check)
    receipt(out, design, replay_result, expand, check)


def receipt(out, design, replay_result, expand, check):
    """Sign the list on first production. Reproduction must never backfill a missing file."""
    files = sorted(f for f in out.rglob("*") if f.is_file() and f != out/"receipt.json")
    record = dict(expanded=expand, total_predictions=replay_result["total_predictions"],
                  raw_scores_verified=replay_result["total_scores"], brief_sha=design["source_hash"],
                  files={f.relative_to(out).as_posix(): sha(f) for f in files},
                  code={f.name: sha(f) for f in sorted(HERE.glob("*.py"))})
    put(out/"receipt.json", record, check)
    print("VERIFIED", out.name, len(files), "files", replay_result["total_scores"], "scores",
          "expanded", expand, flush=True)


if __name__ == "__main__":
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    if not __debug__ or not sys.dont_write_bytecode:
        raise RuntimeError("Run with python -B and assertions enabled")
    parser = argparse.ArgumentParser()
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--tests", action="store_true")
    choice.add_argument("--check", metavar="RUN", default="run01")
    choice.add_argument("--train", metavar="NEW_RUN")
    args = parser.parse_args()
    if args.tests:
        tests()
    else:
        target = (HERE / (args.train or args.check)).resolve()
        if target.parent != HERE or not target.name:
            raise ValueError("Results must stay inside an immediate child of this experiment")
        run(target, args.train is None)
