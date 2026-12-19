"""Separate sensitivity experiment. Hold the primary cohort and frozen engine fixed."""

from concurrent.futures import ProcessPoolExecutor

from experiments.layout14.batch import read, write
from tools.layout17.design import generate

from .analysis import issued
from .blind import verify
from .cases import lots
from .survey import BASE

CONFIG = {"budget": 12, "seed": 29, "weights": {"edge": 3.8, "proximity": 1.35}, "limit": 9, "samples": 4}


def alternative(key):
    old = issued(key)
    r = generate(old["request"], **CONFIG)
    write(BASE / "approach" / (key + ".json"), r)

    def cost(q):
        f = q["facts"]
        return round(2 * f["main_approach_m"] + f["walks_m"], 2)

    if not r["ok"]:
        return {"id": key, "ok": False}
    assert old["case"]["vertical"] == r["case"]["vertical"]
    return {
        "id": key,
        "ok": True,
        "prior": cost(old),
        "updated": cost(r),
        "before": old["facts"]["main_approach_m"],
        "after": r["facts"]["main_approach_m"],
        "waste": r["facts"]["waste_public"],
    }


def main():
    verify()
    data = read(BASE / "analysis.json")["outcomes"]
    keys = [k for k in lots() if data[k]["main_approach_m"] > 45]
    (BASE / "approach").mkdir(exist_ok=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(alternative, keys))
    print(results)
    write(BASE / "sensitivity.json", {"config": CONFIG, "results": results})


if __name__ == "__main__":
    main()
