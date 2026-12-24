"""Isolated, optional repair on this campaign's new court, never fed to cold search."""

from .plates10b import W, ROOT, load
from .search10b import log
from .morph10 import CASES, formulate, offline
from layout_engine.dock10b import dock
import json, sys


def run(label, source="04a"):
    sys.addaudithook(offline)
    assert source in ("04a", "04b")
    t = load(source)
    f = json.loads((ROOT / "frozen.json").read_bytes())
    d = formulate(f["options"][1], CASES[t["case"]])
    # Scope is a functional group and its receiving space, not a placement.
    trial = dock(
        f["problem"], d, t["result"], "_dirty_0", "B_WASTE", t["control"]["seed"], t["control"]["local"]
    )
    if trial["trace"].get("gaps"):
        previous = trial
        trial = dock(
            f["problem"],
            d,
            t["result"],
            "_dirty_0",
            "B_WASTE",
            t["control"]["seed"],
            t["control"]["local"],
            gaps=previous["trace"]["gaps"],
        )
        trial["trace"]["previous"] = previous["trace"]
    if trial["trace"].get("gaps"):
        gaps = trial["trace"]["previous"]["gaps"][:]
        for _ in range(3):
            if not trial["trace"].get("gaps"):
                break
            previous = trial
            gaps.extend(previous["trace"]["gaps"])
            trial = dock(
                f["problem"],
                d,
                t["result"],
                "_dirty_0",
                "B_WASTE",
                t["control"]["seed"],
                t["control"]["local"],
                gaps=gaps,
                expand=True,
            )
            trial["trace"]["previous"] = previous["trace"]
    pos = trial["trace"].get("trial", {})
    with (W / (label + ".json")).open("x", encoding="utf8") as fp:
        json.dump(
            t | dict(case="local repair", result=trial, coarse=pos, errors=trial["errors"], mode="local"),
            fp,
            ensure_ascii=False,
        )
    log(
        f"{label} 独立邻域 {trial['trace']['status']}，错误 {trial['errors'][:3]}，接面 {trial['trace'].get('passive_pairs',[])}"
    )


if __name__ == "__main__":
    run(*sys.argv[1:])
