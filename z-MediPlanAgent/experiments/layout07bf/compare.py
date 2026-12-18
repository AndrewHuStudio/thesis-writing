"""Same briefs, common post-processing and first-six attempt budgets, with failed attempts."""

from itertools import combinations
from collections import Counter
from shapely import Polygon, union_all
from shapely.affinity import rotate, scale, translate
from tools.layout07 import value
from .audit import recheck, get, write, ROOT, formal_graph, quality, polygon, fingerprint


def assess(f, t, c, a, s):
    if not f or not a or not a["summary"]["eligible"]:
        return dict(raw=False, common=False, reason="original")
    assert s and s["complete"] == s["requested"]
    m = quality(f, a, s, formal_graph(t), c["project"])
    shape = union_all([polygon(z) for z in f["spaces"]])
    holes = [Polygon(i) for i in shape.interiors]
    courts = [h for h in holes if not h.buffer(-2.99).is_empty]
    m.update(court_m2=round(sum(h.area for h in courts), 3), instances=len(f["spaces"]))
    reasons = []
    if m["fit"] != m["clinics"] or m["equipment_failed"]:
        reasons.append("fit")
    if m["extended"] and m["extended"]["complete"] != m["clinics"]:
        reasons.append("extension")
    if len(courts) != len(holes):
        reasons.append("void")
    return dict(raw=True, common=not reasons, reason="/".join(reasons), cost=value(m), metrics=m)


def controls(label):
    d = ROOT / "control" / label
    new = get(ROOT / "final" / label / "input.json")
    assert new["project"]["joint_program"].pop("engine") == "district"
    schedules = {}
    old = []
    for mode in ("shared", "gate", "side"):
        sub = d / mode
        c = get(sub / "input.json")
        assert c["brief"] == new["brief"] and c["project"] == new["project"]
        schedules[mode] = get(sub / "study.json")["alternatives"]
    for i in range(max(map(len, schedules.values()))):
        for mode, trials in schedules.items():
            if i >= len(trials):
                continue
            t = get(d / mode / "spatial_topology.json")
            trial = trials[i]
            result = assess(
                trial.get("layout"), t, new, trial.get("assessment"), trial["details"].get("service")
            )
            old.append(dict(id=mode + str(i + 1), **result))
    systems = {"06": old}
    for key, sub in [("07A", d / "A"), ("07BF", ROOT / "final" / label)]:
        c = new if key == "07A" else get(sub / "input.json")
        opts = get(sub / "options.json")
        assert opts["source_sha256"] == fingerprint([c["project"], c["brief"]])
        records = get(sub / ("log.json" if key == "07A" else "issued.json"))
        seq = []
        for x in opts["journal"]["attempts"]:
            if x["status"] != "eligible":
                seq.append(dict(id=None, raw=False, common=False, reason=x["status"]))
                continue
            n = x["candidate"]
            rev = next(row["revision"] for row in records if row["candidate"] == n)
            r = get(sub / f"r{rev:02}.json")
            a, s, _ = recheck(c, r)
            trial = assess(r["floor"], r["topology"], c, a, s)
            assert trial["raw"]
            seq.append(dict(id=n, revision=rev, **trial))
        systems[key] = seq
    print(label, flush=True)
    return systems


def best(trials, n=None):
    tested = trials[:n]
    success = [e for e in tested if e["common"]]
    return dict(
        tested=len(tested),
        raw=sum(z["raw"] for z in tested),
        eligible=len(success),
        best=min(success, key=lambda z: z["cost"]) if success else None,
    )


def shape(r):
    f = r["floor"]
    mass = union_all([polygon(z) for z in f["spaces"]])
    m = translate(mass, -mass.centroid.x, -mass.centroid.y)
    edges = {frozenset((d["from_id"], d["to_id"])) for d in f["openings"] if d["to_id"]}
    return m, edges


def contrast(x, y):
    (a, e), (b, h) = shape(x), shape(y)
    ratios = []
    for theta in range(0, 360, 90):
        for mirror in (1, -1):
            ref = scale(rotate(a, theta, origin=(0, 0)), mirror, 1, origin=(0, 0))
            ratios.append((ref & b).area / (ref | b).area)
    return dict(iou=round(max(ratios), 4), doors=round(len(e & h) / len(e | h), 4), different=len(e ^ h))


def diversity():
    d = ROOT / "final/T"
    records = [get(file) for file in sorted(d.glob("r??.json"))]
    return {
        str(r["metrics"]["candidate"]) + "-" + str(t["metrics"]["candidate"]): contrast(r, t)
        for r, t in combinations(records, 2)
    }


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=3) as pool:
        all_cases = dict(zip("MNH", pool.map(controls, "MNH")))
    write(ROOT / "comparisons.json", dict(cases=all_cases, diversity=diversity()))
    for label, systems in all_cases.items():
        for name, series in systems.items():
            row = best(series)
            print(
                label,
                name,
                Counter(z["reason"] for z in series),
                [(z["id"], z["cost"]) for z in series if z["common"]],
            )
