"""Vary candidate RNG seeds in the existing inference and single-scheme workflow."""
import argparse
from contextlib import nullcontext
from functools import partial
from hashlib import sha256
import importlib
import json
from pathlib import Path
import platform
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BACKEND = ROOT / "s-门诊平面生成系统/backend"
PEDIATRICS = HERE.parent / "20261203_儿科单元必需直连B组/B"
JIAXING = BACKEND / "examples/jiaxing_nuclear_medicine.json"
SEEDS = tuple(range(10000, 10048, 4))
sys.path[:0] = [str(BACKEND), str(ROOT / "m-GCN模型")]

import shapely
import torch
from boundary_layout.loss import generate
from integrations.resources import read_vocabulary
from orchestration.generation_request import generation_input, generation_report
from orchestration.workflow import execute


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def case_inputs(case):
    if case == "pediatrics":
        spec = read(PEDIATRICS / "input.json")
        source = dict(**spec["site"], topology=read(PEDIATRICS / "topology.json"),
                      confirmed_topology=spec["confirmed_topology"])
        return source, spec["program"], [PEDIATRICS / "input.json", PEDIATRICS / "topology.json"]
    source = read(JIAXING)
    source["compare_schemes"] = False  # Stop at the first accepted layout, just as in B.
    return source, source["program"], [JIAXING, ROOT / source["source_annotation"]]


def run(case, folder, seeds, selector=None):
    source, program, files = case_inputs(case)
    vocab = read_vocabulary()
    predictor = importlib.import_module("boundary_layout.predict")
    folder.mkdir(parents=True, exist_ok=False)
    save(folder / "config.json", dict(case=case, seeds=seeds, candidate_count=4, compare_schemes=False,
         selection="production" if selector is None else "confirmed_direct_rerank",
         source_sha256={str(f.relative_to(ROOT).as_posix()): file_hash(f) for f in files},
         python=platform.python_version(), torch=torch.__version__, shapely=shapely.__version__))
    for seed in seeds:
        state = generation_input(source, program, vocab)
        sample = (partial(generate, seed=seed) if selector is None else selector(state, seed))
        binding = (nullcontext() if seed == 10000 and selector is None else patch.object(predictor, "generate", sample))
        with binding:
            state = execute(state, vocab, None, confirmed=True, emit=lambda event: None)
        report = generation_report(source, state)
        selection = report["prediction"]["candidate_selection"]
        assert selection["seed"] == seed and selection["candidates"] == 4
        assert 1 <= len(report["attempts"]) <= 2 and report["program"]["required_connections"]
        assert report["status"] in ("completed", "no_layout_found")
        if case == "pediatrics" and seed == 10000 and selector is None:
            assert report == read(PEDIATRICS / "report.json"), "Published B baseline changed"
        save(folder / f"{seed}.json", report)
        print(case, seed, report["status"], len(report["attempts"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("pediatrics", "jiaxing"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    args = parser.parse_args()
    run(args.case, args.output, args.seeds)
