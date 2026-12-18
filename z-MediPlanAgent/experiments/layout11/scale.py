"""Supplementary detailed commissions at exact room counts, separate from the blind series."""

from concurrent.futures import ProcessPoolExecutor
from random import Random

from experiments.layout10.bench import get, write
from experiments.layout10.sites import synthetic
from experiments.layout10.test_agent import commission, dimensions, project
from tools.layout_geometry.audit import fingerprint

from . import OUT
from .bench import run, sources


def draw(scale, n):
    # Choose the first detailed schedule matching the budget without seeing any geometry.
    seed = f"layout11-scale-{n}"
    rng = Random(seed)
    for attempt in range(1, 10001):
        data = commission(scale, "C", rng)
        if sum(r["count"] for r in data["schedule"] if r["kind"] != "hall") == n:
            break
    else:
        raise ValueError("No matching schedule")
    w, h, t = dimensions(rng, scale)
    lot = synthetic("skew", w + 2 * t, h + 2 * t, t, rng)
    return {
        **data,
        "id": "N" + str(n),
        "project": project(*lot),
        "schedule_draw": attempt,
        "source": "synthetic",
        "seed": seed,
        "scale": scale,
    }


def main():
    lock = get(OUT / "historic/freeze.json")
    assert sources() == lock["files"]
    dest = OUT / "scalecheck"
    dest.mkdir()
    inputs = [draw(s, n) for s, n in [(3, 100), (4, 150), (5, 200)]]
    write(dest / "inputs.json", inputs)
    write(dest / "fingerprints.json", {"source": lock["source"], "inputs": fingerprint(inputs)})
    with ProcessPoolExecutor(3) as pool:
        checks = list(pool.map(run, [(dest, c, "blind") for c in inputs]))
    write(dest / "summary.json", checks)


if __name__ == "__main__":
    main()
