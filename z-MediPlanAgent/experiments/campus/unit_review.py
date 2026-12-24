"""Offline comparisons use the same room set and routes. No reviewed design goes to a solver."""

from collections import Counter, defaultdict
from statistics import mean, median
import json
import sys

from shapely import box, union_all
from layout_engine.boundaries import enclosure, column_audit
from layout_engine.journeys import journeys, endpoint, guide, length
from layout_engine.openings import common
from tools.clinical import conditions
from .ablation import metrics
from .collection import record
from .run import DATA

PREVIOUS = {"L": "hall04", "M": "arrival05", "S": "balance08"}


def measures(plan, k):
    b = plan["boxes"][k]
    axis = common(b, plan["boxes"][plan["access"][k]])[0]
    return [round(b[d + 2] - b[d], 2) for d in [1 - axis, axis]]


def distribution(q, profile):
    types = defaultdict(list)
    for k, r in profile["rooms"].items():
        types[r["kind"]].append(k)
    output = {}
    for kind, keys in types.items():
        sizes = [tuple(measures(q["plan"], k)) for k in keys]
        ratios = [max(b) / min(b) for b in sizes]
        error = [100 * abs(q["clear"][k] / q["project"]["rooms"][k]["area"] - 1) for k in keys]
        output[kind] = dict(
            n=len(keys),
            mape=round(mean(error), 2),
            ratio=round(median(ratios), 2),
            reference=profile["evidence"].get(kind, {}).get("building_median"),
            width=Counter(x for x, y in sizes).most_common(),
            depth=Counter(y for x, y in sizes).most_common(),
            common=Counter(sizes).most_common(1)[0],
        )
    return output


def face_metrics(plan):
    """Measure only adjacent exposed parallel faces on opposite sides of each short step."""
    shape = union_all([box(*b) for b in plan["boxes"].values()]).simplify(0.0001)
    steps = []
    pts = list(shape.exterior.coords)[:-1]
    for i, b in enumerate(pts):
        a, c, d = pts[i - 1], pts[(i + 1) % len(pts)], pts[(i + 2) % len(pts)]
        for axis in (0, 1):
            width = abs(b[1 - axis] - c[1 - axis])
            if not 0.01 < width < 1.999999 or abs(b[axis] - c[axis]) > 0.001:
                continue
            if (b[axis] - a[axis]) * (d[axis] - c[axis]) > 0 and min(
                abs(b[axis] - a[axis]), abs(d[axis] - c[axis])
            ) >= 2:
                steps.append([b, c, round(width, 2)])
    e = enclosure(plan)
    return dict(
        steps=steps,
        outer=round(shape.exterior.length, 1),
        holes=e["axis_holes"],
        voids=e["unassigned_m2"],
        shared=e["shared_m"],
        columns=column_audit(plan),
    )


def connections(q, size):
    p, plan = q["project"], q["plan"]
    # Supplemental door-to-door legs keep the original routing rules and leave the trip list intact.
    tests = [("patient", "B01", "B02")]
    if size == "L":
        tests.extend(
            [
                ("patient", "N03", "P01"),
                ("patient", "N03", "R02"),
                ("patient", "N03", "O02"),
                ("patient", "P01", "R02"),
                ("staff", "G02", "G05"),
                ("staff", "J03", "J05"),
                ("patient", "N01", "N03"),
                ("patient", "N06", "P03"),
                ("patient", "P03", "O02"),
                ("patient", "O02", "O06"),
            ]
        )
    if size == "M":
        tests.extend([("staff", "G02", "G03"), ("staff", "J03", "J04"), ("logistics", "W02", "J04")])
        for i in range(2, 7):
            if i > 2:
                tests.append(("patient", "B01", f"B{i:02}"))
            tests.append(("staff", "B08", f"B{i:02}"))
    if size != "S":
        tests.extend([("patient", "J01", "J02"), ("staff", "J02", "J03"), ("patient", "B02", "J02")])
    stops = [dict(id=a + "-" + b, gate="main", role=role, stops=[a, b]) for role, a, b in tests]
    paths, errors = journeys(dict(p, trips=stops), q["intent"], plan)
    # Sensitivity only. Never open the window to patient transit in the plan.
    delta = None
    for door in plan["doors"]:
        if size != "S" and door["kind"] == "window" and door["a"] == "J02":
            delta = round(length(guide(plan, "J02", door["point"], endpoint(plan, "J02"))), 3)
    cells = defaultdict(set)
    for trip in q["walks"]:
        role = trip["role"] if trip["role"] in ("staff", "waste", "logistics") else "patient"
        cells[role].update(k for k in trip["cells"] if k.startswith("$"))
    return dict(
        distances={x["id"]: x["indoor"] for x in paths},
        errors=errors,
        window_to_centre=delta,
        shared_with_public={k: len(cells[k] & cells["patient"]) for k in ("staff", "waste", "logistics")},
    )


def inspect(q, size):
    profile = conditions(q["project"], [], "flow")
    plan = q["plan"]
    return dict(
        rooms=distribution(q, profile),
        overall=metrics(q["project"], plan, q["clear"], profile),
        faces=face_metrics(plan),
        paths=connections(q, size),
        hall=plan["boxes"]["$hall"],
        posts=q["review"]["metrics"]["corridor_posts"],
    )


def baseline():
    cases = [record("L", b) for b in ("atrium06", "pavilion04", "hall04", "clinical07")]
    rooms = horizontal = double = bands = direct = 0
    for q in cases + [record(s, PREVIOUS[s]) for s in "MS"]:
        f = q["plan"]
        rooms += len(q["project"]["rooms"])
        bands += len(q["intent"]["sections"])
        double += sum(v["load"] == "both" for v in q["intent"]["sections"])
        direct += sum(t["a"] in q["project"]["rooms"] and t["b"] in q["project"]["rooms"] for t in f["doors"])
        if len(q["project"]["rooms"]) == 290:
            horizontal += sum(common(f["boxes"][k], f["boxes"][a])[0] == 1 for k, a in f["access"].items())
    return dict(rooms=rooms, horizontal=horizontal, bands=bands, double=double, direct=direct)


if __name__ == "__main__":
    print(baseline())
    for spec in sys.argv[1:]:
        s, folder = spec.split("=")
        q = record(s, folder)
        result = inspect(q, s)
        result["geometry"] = q["review"]["replay"]
        path = DATA / folder / (s + ".units.json")
        path.write_text(json.dumps(result, ensure_ascii=False), "utf8")
        print(
            spec, result["paths"], result["overall"]["extra"], result["faces"] | {"shared": None}, flush=True
        )
