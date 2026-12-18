"""Repeatable proxy measurements on the verified, unscaled annotation set."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations

import numpy as np
import shapely as sh

from experiments.layout07bf.run import write
from experiments.layout09.survey import DATA, cases, close, margins, read

from . import OUT


def quantiles(x):
    return np.round(np.percentile(x, [25, 50, 75]), 4).tolist() if x else []


def analyse(s):
    nodes = read(s["sample_id"])
    parts, gs, courts, u = cases(nodes)
    room = [i for i, p in enumerate(parts) if p["level"] == "room"]
    spans = defaultdict(list)
    good = {}
    for i in room:
        g = gs[i]
        if g.area < 0.88 * g.envelope.area:
            continue
        a, b, c, d = g.bounds
        short, long = sorted([(c - a) / u, (d - b) / u])
        good[i] = g.bounds
        spans[parts[i]["type"]].append([short, long])
    counts = {}
    tree = sh.STRtree(gs)
    for tol in (0.02, 0.05, 0.10):
        same = near = cross = opposite = correspondences = 0
        frontage = defaultdict(list)
        shared = set()
        for i, b in good.items():
            for j in tree.query(gs[i], predicate="dwithin", distance=tol * u):
                if i == j:
                    continue
                lane = parts[j]["type"] in {"corridor", "hall"}
                if not lane and (j <= i or j not in good):
                    continue
                c = gs[j].bounds
                for a in (0, 1):
                    # test actual boundary segments of non-rectangular circulation
                    for low in (0, 2):
                        q = b[a + low]
                        k = 1 - a
                        if lane:
                            seg = sh.LineString(
                                [(q, b[k]), (q, b[k + 2])] if a == 0 else [(b[k], q), (b[k + 2], q)]
                            )
                            if (seg & gs[j].boundary.buffer(tol * u)).length >= 0.4 * u:
                                frontage[j, a, low].append((q, b[k], b[k + 2], i))
                        elif (
                            abs(c[a + 2 - low] - q) <= tol * u
                            and min(c[k + 2], b[k + 2]) - max(c[k], b[k]) >= 0.4 * u
                        ):
                            if (i, j) in shared:
                                continue
                            shared.add((i, j))
                            near += 1
                            cross += int(parts[i]["scope"] != parts[j]["scope"])
                            same += int(abs(c[k] - b[k]) <= tol * u and abs(c[k + 2] - b[k + 2]) <= tol * u)
        # Match the actual split between two *consecutive* labelled frontages,
        # not the corridor corners. Each split is counted at most once per side.
        cuts = defaultdict(list)
        for key, side in frontage.items():
            for (y, a, b, i), (v, c, d, j) in combinations(side, 2):
                if abs(y - v) > tol * u:
                    continue
                if min(abs(a - d), abs(b - c)) <= tol * u:
                    cuts[key].append((y, (a + d) / 2 if abs(a - d) < abs(b - c) else (b + c) / 2))
        for (j, axis, low), left in list(cuts.items()):
            right = cuts[j, axis, 2]
            if low or not right:
                continue
            unused = set(range(len(right)))
            for y, x in sorted(left):
                # Working across the same circulation object. Constrain the opposed distance.
                eligible = [k for k in unused if 0.2 * u <= y - right[k][0] <= 2.5 * u]
                if not eligible:
                    continue
                k = min(eligible, key=lambda i: abs(x - right[i][1]))
                delta = abs(x - right[k][1]) / u
                if delta <= 0.5:
                    opposite += 1
                    correspondences += int(delta <= tol)
                    unused.remove(k)
        counts[str(tol)] = {
            "pairs": near,
            "flush": same,
            "cross_scope": cross,
            "across": opposite,
            "match": correspondences,
            "frontages": sum(map(len, frontage.values())),
        }
    mass = sh.union_all(gs)
    outline = margins(close(mass, u * 0.025), u)
    return {
        "sample": s["sample_id"],
        "category": s["sample_class"],
        "objects": len(nodes),
        "rooms": len(room),
        "rectilinear": len(good),
        "u_px": u,
        "counts": counts,
        "dimensions": spans,
        "courts": len(courts),
        "hull": outline["hull_fill"],
        "excess": outline["excess"],
    }


def main():
    manifest = (DATA / "manifest.json").read_bytes()
    samples = json.loads(manifest)["samples"]
    rows = [analyse(s) for s in samples]
    assert len(rows) == 110
    summary = {}
    for category in ("A", "B", "C", "all"):
        group = [r for r in rows if category in (r["category"], "all")]
        measurements = {}
        for k in ("consultation", "office", "staff_support", "storage", "toilet"):
            vals = [p for r in group for p in r["dimensions"].get(k, [])]
            measurements[k] = {
                "n": len(vals),
                "short": quantiles([p[0] for p in vals]),
                "long": quantiles([p[1] for p in vals]),
            }
        summary[category] = {
            "n": len(group),
            "objects": sum(r["objects"] for r in group),
            "eligible": sum(r["rectilinear"] for r in group),
            "rooms": sum(r["rooms"] for r in group),
            "metrics": {
                t: sum((Counter(r["counts"][t]) for r in group), Counter()) for t in rows[0]["counts"]
            },
            "measurements": measurements,
            "hull": quantiles([r["hull"] for r in group]),
            "excess": quantiles([r["excess"] for r in group]),
        }
    OUT.mkdir(exist_ok=True, parents=True)
    write(OUT / "survey.json", {"manifest": sha256(manifest).hexdigest(), "summary": summary, "rows": rows})
    print(summary["all"])


if __name__ == "__main__":
    main()
