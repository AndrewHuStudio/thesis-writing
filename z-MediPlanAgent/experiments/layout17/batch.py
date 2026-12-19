"""Generate named experiments. Results are isolated by run; never edit a plan in place."""

import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

from core.workspace import ACCEPTANCE
from experiments.layout14.batch import write
from tools.layout17.design import design, intent, program

from .cases import inputs

ROOT = ACCEPTANCE / "layout17"


def run(folder, name, raw, kwargs):
    path = ROOT / folder
    c = program(raw)
    g = intent(c)
    selected, trials = design(c, g, **kwargs)
    keys = []
    stats = []
    for i, r in enumerate(selected):
        k = name + ("-" + str(i + 1) if kwargs.get("count", 1) > 1 else "")
        write(path / "issued" / (k + ".json"), r | {"request": raw})
        keys.append(k)
        stats.append(
            [r["facts"][t] for t in ["walks_m", "waste_public", "staff_wait", "straight_m", "circulation"]]
        )
    write(
        path / "runs" / (name + ".json"), {"keys": keys, "trials": trials, "config": kwargs, "request": raw}
    )
    errors = [t.get("issues", [])[:1] for t in trials if not t["ok"]]
    return name, len(trials), stats, str(errors)[:180]


def execute(folder, items, workers=7):
    (ROOT / folder / "issued").mkdir(parents=True, exist_ok=True)
    (ROOT / folder / "runs").mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(run, folder, *x) for x in items]
        for job in as_completed(jobs):
            print(job.result(), flush=True)


def main():
    folder, *names = sys.argv[1:]
    data = inputs()
    jobs = [
        (
            k,
            data[k],
            {"count": 5, "limit": 23, "samples": 10, "budget": 18}
            if k == "Campus"
            else {"limit": 9, "budget": 10, "samples": 3},
        )
        for k in names or data
    ]
    execute(folder, jobs)


if __name__ == "__main__":
    main()
