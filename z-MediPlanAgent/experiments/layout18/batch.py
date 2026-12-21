"""Reproducible paired runs, one immutable directory per campaign."""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT, TEMP
from experiments.layout14.batch import read, write
from experiments.layout17.cases import inputs
from tools.layout17.topology import program, intent

BASE = ACCEPTANCE / "layout18"
ARCHIVE = ROOT / "../docs/layout/layout17/evidence.zip"
MATRIX = ("Base", "Medium", "Campus", "Slender", "Elbow", "Regional")
CONTROL = {"budget": 8, "limit": 5, "seed": 0}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def problems():
    with ZipFile(ARCHIVE) as z:
        marked = json.loads(z.read("layout17/marked.json"))["request"]
    return inputs() | {"Marked": marked}


def historic():
    # Load the pre-correction package under a distinct import name. Never replace current files.
    folder = TEMP / "layout18" / str(os.getpid()) / "prior17"
    folder.mkdir(parents=True, exist_ok=True)
    with ZipFile(ARCHIVE) as z:
        checks = json.loads(z.read("sha256.json"))
        for path in (ROOT / "tools/layout17").glob("*.py"):
            key = "src/tools/layout17/" + path.name
            data = z.read(key)
            assert sha256(data).hexdigest() == checks[key]
            (folder / path.name).write_bytes(data)
    sys.path.insert(0, str(folder.parent))
    from prior17.design import design

    return design


def execute(root, key, raw, mode, params):
    c = program(raw)
    if mode in {"original", "aligned"}:
        from tools.layout17.design import design

        search = historic() if mode == "original" else design
        chosen, trials = search(c, intent(c), samples=params["limit"], **params)
        for r in chosen:
            r["method"] = mode
        record = {"trials": trials}
    else:
        from tools.layout18.design import explore

        def keep(idx, result):
            write(root / "candidates" / f"{key}-{idx}.json", result | {"request": raw})

        chosen, record = explore(c, mode=mode, keep=keep, **params)
    labels = []
    for i, result in enumerate(chosen):
        label = key if i == 0 else f"{key}-{i+1}"
        write(root / "issued" / f"{label}.json", result | {"request": raw})
        labels.append(label)
    write(
        root / "runs" / f"{key}.json",
        {
            "keys": labels,
            "mode": mode,
            "config": params,
            "request": raw,
            "approved": c,
            **record,
        },
    )
    briefs = [
        [r["facts"][k] for k in ("walks_m", "main_approach_m", "straight_m", "staff_wait", "circulation")]
        for r in chosen
    ]
    failures = [r.get("issues", [])[:1] for r in record["trials"] if not r["ok"]]
    return key, briefs, str(failures)[:200]


def sources():
    paths = [p for spec in ("tools/layout1*/*.py", "experiments/layout18/*.py") for p in ROOT.glob(spec)]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def run(folder, jobs, workers=9):
    root = BASE / folder
    root.mkdir(parents=True, exist_ok=False)
    for name in ("runs", "issued", "candidates"):
        (root / name).mkdir()
    write(
        root / "study.json",
        {
            "jobs": jobs,
            "source": sources(),
            "archive_sha256": digest(ARCHIVE),
            "hashseed": os.environ.get("PYTHONHASHSEED"),
        },
    )
    with ProcessPoolExecutor(max_workers=workers) as executor:
        calls = [executor.submit(execute, root, *args) for args in jobs]
        for future in as_completed(calls):
            print(future.result(), flush=True)


def main():
    folder, switches, *names = sys.argv[1:]
    data = problems()
    jobs = []
    for mode in switches.split(","):
        for name in names or MATRIX:
            params = CONTROL.copy()
            if mode == "study":
                params.update(budget=12, limit=10)
                if name == "Campus":
                    params.update(budget=18, limit=20, count=5)
            jobs.append((mode + "-" + name, data[name], mode, params))
    run(folder, jobs)


if __name__ == "__main__":
    main()
