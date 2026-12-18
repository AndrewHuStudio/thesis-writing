"""Post-freeze comparison on disclosed sites. Separate from the first-choice trial."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

from shapely import box

from tools.layout10.search import solve
from tools.layout_geometry.audit import fingerprint

from . import DOC, OUT
from .audit_site import check
from .bench import freeze, get, signature, write
from .issue import csv, designs
from .test_agent import project, schedule

CASES = ("F", "Y09", "S02", "S04", "S05", "S08", "court")
MODES = ("balanced", "flow", "compact", "daylight")
DEST = OUT / "strategies"


def commission(case):
    if case == "court":
        land = project(
            box(0, 0, 94, 90),
            box(4, 4, 90, 86),
            [(47, 0), (30, 90), (60, 90)],
            [("court", box(44, 41, 50, 49))],
        )
        return {
            "id": case,
            "project": land,
            "schedule": schedule(2),
            "required": [],
            "level": "C",
            "source": "regression",
        }
    return get(dict(designs())[case].parent / "input.json")


def run(job):
    case, mode = job
    folder = DEST / case / mode
    folder.mkdir(parents=True, exist_ok=False)
    c = commission(case)
    write(folder / "input.json", c)
    journal = {}
    opts = solve(c["project"], c["schedule"], c["required"], strategy=mode, seed=10, journal=journal)
    write(folder / "journal.json", journal)
    if mode == "balanced" and case != "court":
        assert opts[0]["digest"] == get(dict(designs())[case])["digest"]
    result = []
    for i, p in enumerate(opts, 1):
        audit = check(c, p)
        write(folder / f"r{i:02}.json", p)
        write(folder / f"client{i:02}.json", audit)
        result.append(
            dict(
                case=case,
                mode=mode,
                rank=i,
                ok=audit["ok"] and not p["issues"],
                digest=p["digest"],
                topology=signature(p),
                problems=" ".join(p["issues"] + audit["issues"]),
                **p["metrics"],
            )
        )
    if not opts:
        result.append({"case": case, "mode": mode, "rank": 0, "ok": False, "problems": "no option"})
    write(folder / "result.json", result)
    print(case, mode, len(opts), result[0]["ok"], flush=True)


def measure():
    lock = get(OUT / "fresh/lock.json")
    assert freeze() == lock["files"]
    jobs = list(product(CASES, MODES))
    config = {
        "cases": CASES,
        "modes": MODES,
        "seed": 10,
        "source": lock["source"],
        "script": fingerprint(Path(__file__).read_text(encoding="utf8")),
    }
    if not DEST.exists():
        DEST.mkdir()
        write(DEST / "protocol.json", config)
    assert fingerprint(config) == fingerprint(get(DEST / "protocol.json"))
    todo = [j for j in jobs if not (DEST / j[0] / j[1] / "result.json").exists()]
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(run, todo))
    assert freeze() == lock["files"]
    csv(DOC / "strategies.csv", [r for case, mode in jobs for r in get(DEST / case / mode / "result.json")])


if __name__ == "__main__":
    measure()
