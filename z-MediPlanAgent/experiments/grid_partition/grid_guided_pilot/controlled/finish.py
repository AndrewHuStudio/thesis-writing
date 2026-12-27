"""Check paired inputs and render only the lowest-cost geometry."""

from paired import OUT, write, json, sys, hashlib
from judge import assess, b, design
from sheet import plot
from collections import Counter
from statistics import mean
from copy import deepcopy
import pymupdf


def read(f):
    return json.loads(f.read_bytes())


def describe(r):
    facts = r["facts"]
    j = facts["journeys"]
    return dict(
        mean=j["mean"],
        worst=j["worst"],
        branch=j["branch"],
        patient_mean=j["patient_mean"],
        patient_max=j["patient_max"],
        walls=facts["walls"],
        free=facts["reserve"],
        span=facts["metrics"]["max_bay"],
        posts=len(facts["free_posts"]),
        width=min(map(min, facts["metrics"]["widths"].values())),
        openings=Counter(d["mode"] for d in r["plan"]["doors"]),
        cost=facts["cost"],
    )


def finish(root):
    old = read(OUT.parent / "equalResult/locked.json")
    old["facts"] = assess(old["base"], old["plan"])
    summary = dict(previous=describe(old))
    finalists = []
    arms = []
    for tag in ("area", "axis"):
        folder = root / tag
        meta = read(folder / "starts.json")
        bases = {x["draw"]: x for x in meta.pop("bases")}
        arms.append((meta, bases))
        elapsed = read(folder / "elapsed.json")
        report = read(folder / "review.json")
        scores = report["ranking"]
        rows = {i: read(folder / f"check-{i}.json") for i in bases}
        good = {i: describe(r) for i, r in rows.items() if "facts" in r}
        raw = [
            r["options"][0]["routes"]
            for r in rows.values()
            if r["options"] and "routes" in r["options"][0]
        ]
        cost, i = scores[0]
        r = rows[i]
        finalists.append((cost, i, tag, bases[i], r))
        summary[tag] = dict(
            count=len(bases),
            solver=Counter(x["status"] for x in rows.values()),
            valid=len(good),
            raw_valid=len(raw),
            start=meta["seconds"],
            cp=elapsed["seconds"] - meta["seconds"],
            check=report["seconds"],
            total=elapsed["seconds"] + report["seconds"],
            spent=elapsed["spent"],
            average={k: mean(v[k] for v in good.values()) for k in ("mean", "worst", "branch")},
            raw_average={k: mean(v[k] for v in raw) for k in ("mean", "worst", "branch")},
            wall_count=sum(any(v["free"]) for v in good.values()),
            best=i,
            result=good[i],
        )
    (a, x), (z, y) = arms
    for k in (
        "seed",
        "draws",
        "tries",
        "pitch",
        "total_budget",
        "source",
        "tree_digest",
        "versions",
    ):
        assert a[k] == z[k]
    summary["matched"] = dict(
        same=sorted(i for i in x.keys() & y.keys() if x[i] == y[i]),
        different=sorted(i for i in x.keys() & y.keys() if x[i] != y[i]),
        area_only=sorted(x.keys() - y.keys()),
        axis_only=sorted(y.keys() - x.keys()),
        identical_best=finalists[0][-1]["plan"] == finalists[1][-1]["plan"],
    )
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    write(root / "comparison.json", summary)
    cost, i, tag, base, r = min(finalists, key=lambda x: (x[0], x[1]))
    if cost >= summary["previous"]["cost"]:
        return
    assert assess(base, r["plan"])["cost"] == cost
    display = deepcopy(b)
    for room in display["rooms"].values():
        if room.get("source") == "Analyst":
            room.pop("annotation", None)
    saved = root / "locked.json"
    write(
        saved,
        dict(
            source=[tag, i, r["mode"]],
            brief=display,
            base=base,
            plan=r["plan"],
            design=design,
            **r["facts"],
        ),
    )
    write(root / "lock-digest.json", dict(sha256=hashlib.sha256(saved.read_bytes()).hexdigest()))
    plot(root / "plan.pdf", root)
    doc = pymupdf.open(root / "plan.pdf")
    assert len(doc) == 1 and doc[0].get_text().count("诊室 ") >= 15
    print(root / "plan.pdf")


if __name__ == "__main__":
    finish(OUT / sys.argv[1])
