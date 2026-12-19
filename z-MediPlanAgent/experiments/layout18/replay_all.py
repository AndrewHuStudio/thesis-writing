"""Recompute all final trials; independently remeasure the two developmental snapshots."""

from concurrent.futures import ProcessPoolExecutor, as_completed

from .batch import BASE, read, write
from .reproduce import compare


def main():
    batches = (
        "baseline",
        "pilot",
        "revision",
        "ablation",
        "showcase",
        "holdout",
        "refine",
    )
    tasks = [
        (batch, job[0])
        for batch in batches
        for job in read(BASE / batch / "study.json")["jobs"]
    ]
    results = {}
    with ProcessPoolExecutor(max_workers=10) as pool:
        calls = [pool.submit(compare, [batch], [key]) for batch, key in tasks]
        for call in as_completed(calls):
            results.update(call.result())
    if len(results) != len(tasks):
        raise ValueError("Missing study")
    path = BASE / "replay-all.json"
    if path.exists() and read(path) != results:
        raise ValueError("Results differ from archive")
    if not path.exists():
        write(path, dict(sorted(results.items())))


if __name__ == "__main__":
    main()
