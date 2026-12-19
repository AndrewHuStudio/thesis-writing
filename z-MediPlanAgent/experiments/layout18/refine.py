"""Additional post-freeze stress test. Only synthetic/previously opened sites; no holdout tuning."""

import sys
from .batch import BASE, read, run, write


def routes(r):
    q = r["objectives"].copy()
    entries = r["clearance"]["entries"]
    for role in ("staff", "logistics", "waste"):
        trips = r["review"]["journeys"]["routes"].get(role, [])
        q[role + "_worst"] = round(
            max(
                (
                    t["length_m"] + entries[t["stops"][-1 if role == "waste" else 0]]["approach_m"]
                    for t in trips
                ),
                default=0,
            ),
            2,
        )
    return q


def flags(r):
    m = routes(r)
    return [k for k, v in {"straight": 60, "urgent": 200, "waste_worst": 120}.items() if m[k] > v]


def inspect(before, after):
    a, b = routes(before), routes(after)
    delta = {k: round(b[k] - a[k], 5) for k in a}
    # Compare all travel classes and demand, including secondary site gates.
    limits = dict(
        total=10,
        urgent=15,
        staff_wait=0,
        clean_pairs=0,
        waste_public=0,
        blind=2,
        straight=6,
        share=0.015,
        supply=1,
        fissure=4,
        service=6,
        staff_worst=25,
        logistics_worst=25,
        waste_worst=15,
        staff_overlap=10,
    )
    blocked = [k for k, v in limits.items() if delta[k] > v]
    gain = [k for k in flags(before) if delta[k] <= -10]
    return dict(
        delta=delta,
        blocked=blocked,
        improved=gain,
        adopt=bool(gain and not blocked and len(flags(after)) < len(flags(before))),
    )


def main():
    source = BASE / "showcase"
    jobs = []
    records = {}
    for p in sorted((source / "runs").glob("study*.json")):
        raw = read(p)["request"]
        before = read(source / "issued" / p.name)
        concerns = flags(before)
        if not concerns or before["case"]["compact"]:
            continue
        records[p.stem] = {"first": routes(before), "trigger": concerns, "tests": [], "replacement": None}
        weights = dict(
            edge=3.2,
            proximity=1.7,
            branch=2.4 if "straight" in concerns else 1.1,
            garden=0.45,
            concentration=0.85,
        )
        jobs.append((p.stem, raw, "full", dict(weights=weights, seed=23, budget=10, limit=7)))
    if sys.argv[1:] != ["audit"]:
        run("refine", jobs)
    folder = BASE / "refine"
    for key, record in records.items():
        old = read(source / "issued" / (key + ".json"))
        for t in read(folder / "runs" / (key + ".json"))["trials"]:
            if not t["ok"]:
                continue
            p = folder / "candidates" / f"{key}-{t['index']}.json"
            r = read(p)
            assert r["request"] == old["request"] and r["case"]["vertical"] == old["case"]["vertical"]
            decision = inspect(old, r)
            record["tests"].append(decision | {"key": p.stem, "after": routes(r)})
            if decision["adopt"] and not record["replacement"]:
                record["replacement"] = p.stem
        print(key, record["trigger"], record["replacement"])
    write(folder / "tradeoffs.json", records)


if __name__ == "__main__":
    main()
