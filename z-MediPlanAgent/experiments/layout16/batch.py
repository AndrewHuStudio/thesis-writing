"""Reproducible cases and matched Layout15 comparisons. Do not write into earlier experiments."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from hashlib import sha256

from experiments.layout12.commissions import questions, request
from experiments.layout14.batch import read, write
from tools.layout16.generate import generate
from tools.layout16.review import examine
from tools.layout16.topology import FORMS

from .survey import BASE


def bare(key):
    s = questions()[key]["project"]["layout_site"]
    return {
        "boundary": s["boundary"],
        "buildable_areas": s["buildable_areas"],
        "entrance_anchors": [s["entrance_anchors"][0]["point"]],
    }


def samples():
    q = questions()
    sharp = request("Notch", 10, 8, "notch", access="split")
    sharp["project"]["layout_site"]["entrance_anchors"] += [
        {"role": "emergency", "point": [155, 34], "id": "ambulance-1"},
        {"role": "inpatient", "point": [0, 30], "id": "admit-1"},
    ]
    yield "Notch", "bridge", sharp
    for name in ("Campus", "Regional", "Medium", "Large", "Base", "Skew", "Small", "Mixed"):
        for form in FORMS if name == "Campus" else ["ring", "cross"] if name == "Regional" else ["ring"]:
            yield name, form, q[name]
    for key in ("Base", "Regional", "Campus", "Medium"):
        yield key + "-site", "ring", bare(key)
    for key in ("Campus", "Regional", "Medium", "Large", "Base", "Mixed"):
        yield key, "linked", q[key]


def run(args):
    (name, form, req), folder = args
    label = name + "-" + form
    if form == "linked":
        path = BASE.parent / "layout15/issued" / (label + ".json")
        r = read(path)
        if not r["ok"] or r["request"] != req:
            raise ValueError("Incomparable baseline " + name)
        r["review"] = examine(r)
        r["baseline_sha256"] = sha256(path.read_bytes()).hexdigest()
        r["ok"] = r["review"]["ok"]
    else:
        r = generate(req, form)
    write(folder / (label + ".json"), r)
    write(BASE / "issued" / (label + ".json"), r)
    row = {
        "label": label,
        "ok": r["ok"],
        "issues": r["issues"],
        "trials": r.get("trials", []) if form != "linked" else [],
    }
    if r["ok"]:
        v = r["review"]
        metrics = v["metrics"]
        j = v["journeys"]
        row.update(
            version=15 if form == "linked" else 16,
            departments=len(r["case"].get("hospital", req.get("departments", {}))),
            load=r["case"].get("load", sum(req.get("departments", {}).values())),
            **{
                k: metrics[k]
                for k in (
                    "area_m2",
                    "count",
                    "clinics",
                    "ground",
                    "columns",
                    "windows",
                    "functions",
                    "repeat_fraction",
                    "lobby_long",
                    "staff_wait",
                    "waste_public",
                    "outpatient_m",
                    "service_max_m",
                    "shares",
                )
            },
            straight=metrics["straight"]["m"],
            warnings=v["warnings"],
            summary=j["summary"],
            contacts=j["contacts"],
            before=j["unweighted"],
            vertical=v["vertical"],
        )
    print(
        label, row["ok"], row.get("outpatient_m"), row.get("straight"), str(row["issues"])[:180], flush=True
    )
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    (BASE / "issued").mkdir(exist_ok=True, parents=True)
    requests = list(samples())
    todo = [x for x in requests if not args.names or "-".join(x[:2]) in args.names]
    if not todo:
        raise ValueError("Unknown case")
    folder = BASE / "batches" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(run, [(t, folder) for t in todo]))
    write(folder / "table.json", rows)
    index = BASE / "table.json"
    if args.names and index.exists():
        previous = {r["label"]: r for r in read(index) + rows}
        rows = [previous["-".join(x[:2])] for x in requests if "-".join(x[:2]) in previous]
    write(index, rows)


if __name__ == "__main__":
    main()
