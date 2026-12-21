"""Warm the raw response cache in one CPU process. No labels or geometry enter the model."""

import argparse
import json
import os
import subprocess
from math import comb
from pathlib import Path
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout17.cases import inputs
from tools.layout17.topology import program
from tools.layout18.relations import (
    CACHE,
    cache_path,
    digest,
    local_projection,
    predict,
    predict_local,
    projection,
)
from tools.topology_gcn import FROZEN_RUN, MAX_SPACES, MODEL_DIR, MODELS, REPO


def commissions():
    requests = inputs()
    path = ACCEPTANCE / "layout17/marked.json"
    if path.exists():
        marked = json.loads(path.read_bytes())
    else:
        with ZipFile(ROOT / "../docs/layout/layout17/evidence.zip") as archive:
            marked = json.loads(archive.read("layout17/marked.json"))
    requests["Marked"] = marked["request"]
    return requests


def populate(cases, models=MODELS, *, rerun=False):
    CACHE.mkdir(parents=True, exist_ok=True)
    jobs = {}
    for c in cases.values():
        for topology in [projection(c), *(local_projection(c, g) for g in c["departments"])]:
            for model in models:
                path = cache_path(topology, model)
                if rerun or not path.is_file():
                    count = comb(len(topology["instances"]), 2)
                    jobs[path] = {
                        "topology": topology,
                        "model": model,
                        "limit": min(MAX_SPACES, count),
                        "run": str(FROZEN_RUN),
                    }
    if jobs:
        python = (
            os.environ.get("MEDIPLAN_PREDICTION_PYTHON")
            or os.environ.get("MEDIPLAN_GCN_PYTHON")
            or REPO / ".venv/gcn-win/Scripts/python.exe"
        )
        command = [
            str(Path(python).resolve()),
            "-B",
            "-X",
            "utf8",
            str(Path(__file__).with_name("predict_worker.py")),
        ]
        result = subprocess.run(
            command,
            cwd=MODEL_DIR,
            input=json.dumps(list(jobs.values())),
            stdout=subprocess.PIPE,
            encoding="utf8",
            check=True,
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for path, raw in zip(jobs, json.loads(result.stdout), strict=True):
            body = {"topology": jobs[path]["topology"], "result": raw}
            payload = {"sha256": digest(body), "data": body}
            if path.exists():
                if json.loads(path.read_bytes()) != payload:
                    raise ValueError(f"Rerun diverged from saved prediction: {path.name}")
                continue
            with path.open("x", encoding="utf8") as f:
                json.dump(payload, f, ensure_ascii=False, allow_nan=False)

    for name, c in cases.items():
        for model in models:
            r = predict(c, model)
            local = {g: len(predict_local(c, g, model)["pairs"]) for g in c["departments"]}
            print(
                name, model, r["nodes"], len(r["pairs"]), len(r["blocked"]), r["input_sha256"][:10], local
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rerun", action="store_true", help="Recompute all requests and compare each saved result"
    )
    parser.add_argument(
        "--request", type=Path, help="A JSON commission to add in place of the standard series"
    )
    opts = parser.parse_args()
    requests = commissions() if opts.request is None else {"extra": json.loads(opts.request.read_bytes())}
    populate({k: program(v) for k, v in requests.items()}, rerun=opts.rerun)


if __name__ == "__main__":
    main()
