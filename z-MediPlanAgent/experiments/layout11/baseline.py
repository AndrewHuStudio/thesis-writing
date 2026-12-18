"""Reread the five prior series and repeat only the pre-detail site filter for batch fresh."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from csv import DictReader

import shapely as sh

from experiments.layout10 import OUT as OLD
from experiments.layout10.bench import get, signature, write
from tools.layout10.location import domain, position
from tools.layout10.partition import frames, instances
from tools.layout_design import polygon

from . import DOC, OUT
from .bench import sources


def measure(c):
    tally = Counter()
    p = c["project"]
    land = domain(p)
    sh.prepare(land)
    fixed = [polygon(r) for r in p.get("fixed_objects", [])]
    anchor = p["layout_site"]["entrance_anchors"][0]["point"]
    for f in frames(instances(c["schedule"]), c["required"], "balanced", 10, 0.16, p):
        cut = f["recess"]
        kind = "full" if not cut else ("corner" if cut[1] == 0 else "inner")
        tally["raw_" + kind] += 1
        if position(f, land, anchor, 0.24 - 0.16 / 2, fixed, False):
            tally["fit_" + kind] += 1
    path = OLD / "fresh" / c["id"]
    log = get(path / "journal.json")
    assert sum(tally["raw_" + s] for s in ("full", "corner", "inner")) == log["frames"]
    assert sum(tally["fit_" + s] for s in ("full", "corner", "inner")) == log["fit"]
    for i, row in enumerate(log["attempts"]):
        cut = row["params"]["recess_local"]
        kind = "full" if not cut else ("corner" if cut[1] == 0 else "inner")
        tally["detail_" + kind] += 1
        if i == 0:
            p = get(path / "r01.json")
            tally[
                "lead_"
                + ("inner" if p["metrics"]["inside"] else "corner" if p["metrics"]["open"] else "full")
            ] += 1
    return c["id"], tally


def main():
    current = sources()
    locked = get(OLD / "fresh/lock.json")["files"]
    names = [k for k in locked if k.startswith("tools/layout10/")]
    for key in names:
        assert locked[key] == current[key], key
    rows = Counter()
    problems = Counter()
    with (DOC.parent / "layout10/trials.csv").open(encoding="utf-8-sig") as fh:
        for row in DictReader(fh):
            folder = OLD / row["batch"] / row["case"]
            p = get(folder / f"r{int(row['rank']):02}.json")
            assert (
                row["topology"] == signature(p) and float(row["patient_m"]) == p["metrics"]["patient_m"]
            )
            rows[row["batch"]] += 1
            problems[row["batch"]] += int(bool(row["problems"]))
    with ProcessPoolExecutor(8) as pool:
        by_site = dict(pool.map(measure, get(OLD / "fresh/inputs.json")))
    result = {
        "locked": names,
        "records": rows,
        "problems": problems,
        "totals": sum(by_site.values(), Counter()),
        "sites": by_site,
    }
    print(rows, problems, result["totals"])
    write(OUT / "baseline.json", result)


if __name__ == "__main__":
    main()
