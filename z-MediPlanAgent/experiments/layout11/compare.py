"""Recompute differences under all eight axis-preserving rigid symmetries."""

from collections import Counter
from csv import DictWriter
from itertools import combinations, product
from statistics import median

import shapely as sh
from shapely import affinity

from experiments.layout10.bench import get, write
from tools.layout_design import polygon
from tools.layout_geometry.audit import fingerprint

from . import DOC, OUT
from .bench import folder, sources


def table(name, rows):
    with (DOC / name).open("w", encoding="utf-8-sig", newline="") as f:
        cols = list(dict.fromkeys(k for r in rows for k in r))
        w = DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def rigid(p):
    """Unlabelled room geometry, in integer millimetres, without halls and circulation."""
    boxes = [r["box"] for r in p["rooms"] if r["kind"] not in ("corridor", "hall")]
    variants = []
    for swap, i, j in product((0, 1), (1, -1), (1, -1)):
        transformed = []
        for b in boxes:
            x, u = sorted([i * b[swap], i * b[swap + 2]])
            y, v = sorted([j * b[1 - swap], j * b[3 - swap]])
            transformed.append((x, y, u, v))
        low = [min(b[k] for b in transformed) for k in (0, 1)]
        variants.append(
            sorted([round(1000 * (a - low[k % 2])) for k, a in enumerate(b)] for b in transformed)
        )
    return fingerprint(min(variants))


def geometry(p):
    return sh.union_all([sh.box(*r["box"]) for r in p["rooms"]]).simplify(0.000001)


def overlap(mass, other):
    def centered(g):
        x, y = g.centroid.coords[0]
        return affinity.translate(g, -x, -y)

    a, b = centered(mass), centered(other)
    best = 0
    for sx in (-1, 1):
        for angle in (0, 90, 180, 270):
            c = affinity.rotate(affinity.scale(b, xfact=sx, origin=(0, 0)), angle, origin=(0, 0))
            best = max(best, (a & c).area / (a | c).area)
    return round(best, 5)


def court(c, mass):
    holes = [sh.Polygon(ring) for ring in mass.interiors]
    return sum(
        any(h.covers(polygon(obj)) for h in holes)
        for obj in c["project"].get("fixed_objects", [])
        if obj["kind"] == "court"
    )


def pair(batch, key, i, j, a, b):
    m, n = a["metrics"], b["metrics"]
    return {
        "batch": batch,
        "case": key,
        "left": i,
        "right": j,
        "network_changed": m["structure"] != n["structure"],
        "same_geometry": rigid(a) == rigid(b),
        "aligned_iou": overlap(geometry(a), geometry(b)),
        **{
            k: round(n[k] - m[k], 5)
            for k in (
                "center_spread",
                "same_wait",
                "direct_wait",
                "cycles",
                "cross_axis",
                "longest_run",
                "repeated",
                "holes",
                "corners",
                "hull_fill",
                "traffic_share",
            )
        },
    }


def summary(ms):
    return {
        "n": len(ms),
        "rect": sum(m["corners"] == 4 and not m["holes"] for m in ms),
        "six": sum(m["corners"] == 6 and not m["holes"] for m in ms),
        "with_slits": sum(m["slit8"] > 0 for m in ms),
        "shared_waste": sum(m["clean_soiled_corridors"] > 0 for m in ms),
        **{
            k: round(median(m[k] for m in ms), 5)
            for k in (
                "patient_m",
                "patient_max_m",
                "staff_m",
                "traffic_share",
                "cycles",
                "cross_axis",
                "row6",
                "repeated",
                "longest_run",
                "hull_fill",
                "approach_m",
                "extended_m",
                "delivery_m",
                "exposed",
                "footprint_m2",
            )
        },
        **{
            k: sum(m[k] for m in ms)
            for k in (
                "direct_wait",
                "same_wait",
                "clinics",
                "staff_wait",
                "near",
                "aligned",
                "opportunities",
                "holes",
                "steps",
                "rooms",
                "seats",
            )
        },
        "max_error": max(m["area_error"] for m in ms),
    }


def main():
    rows, changes, sites, methods = [], [], [], []
    totals = {}
    for batch in ("historic", "heldout"):
        home = OUT / batch
        lock = get(home / "freeze.json")
        assert lock["files"] == sources() and get(home / "summary.json")["source"] == lock["source"]
        baseline = []
        lead = []
        counts = Counter()
        options = Counter()
        chosen = {"growth": [], "slicing": []}
        for c in get(home / "inputs.json"):
            key = c["id"]
            path = home / key
            result = get(path / "result.json")
            j = get(path / "journal.json")
            assert result["ok"] and c == get(path / "input.json")
            options[len(result["options"])] += 1
            if "baseline" in result and key.startswith(("O", "D", "S")):
                baseline.append(result["baseline"]["metrics"])
            lead.append(result["options"][0]["metrics"])
            if "baseline" in result:
                m = result["baseline"]["metrics"]
                rows.append(
                    {
                        "batch": "10",
                        "id": key,
                        "rank": 1,
                        "method": "grid",
                        **{k: v for k, v in m.items() if not isinstance(v, (dict, list))},
                    }
                )
            plans = []
            for rank, o in enumerate(result["options"], 1):
                assert o["ok"]
                p = get(path / f"r{rank:02}.json")
                assert p["digest"] == o["digest"]
                plans.append(p)
                rows.append(
                    {
                        "batch": batch,
                        "id": key,
                        "rank": rank,
                        "method": o["method"],
                        "enclosed": court(c, geometry(p)),
                        "geometry": rigid(p),
                        "digest": p["digest"],
                        **{k: v for k, v in o["metrics"].items() if not isinstance(v, (dict, list))},
                    }
                )
            for (i, a), (l, b) in combinations(enumerate(plans, 1), 2):
                changes.append(pair(batch, key, i, l, a, b))
            for name, n in j["frames"].items():
                subset = [a for a in j["attempts"] if a["method"] == name]
                passing = [r["metrics"] for r in subset if not r["issues"]]
                best = min(passing, key=lambda m: m["design_cost"]) if passing else None
                if best:
                    chosen[name].append(best)
                counts[name + "_raw"] += n
                counts[name + "_detail"] += len(subset)
                counts[name + "_pass"] += len(passing)
                counts[name + "_wins"] += int(name == result["options"][0]["method"])
                methods.append(
                    {
                        "batch": batch,
                        "id": key,
                        "method": name,
                        "frames": n,
                        "detail": len(subset),
                        "eligible": len(passing),
                        "first": name == result["options"][0]["method"],
                        **{k: v for k, v in (best or {}).items() if not isinstance(v, (dict, list))},
                    }
                )
        for i in range(6):
            a, b = ("O" + str(i), "D" + str(i))
            c, d = (get(home / k / "input.json") for k in (a, b))
            assert c["schedule"] == d["schedule"] and c["required"] == d["required"]
            for label, source in [(batch, lambda k, home=home: home / k)] + (
                [("10", folder)] if batch == "historic" else []
            ):
                p, q = (get(source(k) / "r01.json") for k in (a, b))
                if label == "10":
                    from tools.layout11.structure import profile

                    for plan in (p, q):
                        plan["metrics"].update(profile(plan))
                sites.append(pair(label, a + "/" + b, 1, 1, p, q))
        totals[batch] = {
            "totals": dict(counts),
            "options": dict(options),
            "all": summary(lead),
            **{name: summary(values) for name, values in chosen.items() if values},
        }
        if baseline:
            totals["replay"] = {"before": summary(baseline), "after": summary(lead[-21:])}
    for name, results in [
        ("plans", rows),
        ("alternatives", changes),
        ("sites", sites),
        ("methods", methods),
    ]:
        table(name + ".csv", results)
    write(OUT / "comparison.json", totals)
    print(
        "Pairs",
        len(changes),
        "unchanged graph",
        sum(not c["network_changed"] for c in changes),
        "identical geometry",
        sum(c["same_geometry"] for c in changes),
    )
    print(totals["replay"])


if __name__ == "__main__":
    main()
