"""Secondary checks on issued schemes, without updating any of the search inputs."""

import csv
from statistics import median
from concurrent.futures import ProcessPoolExecutor
import networkx as nx
from experiments.layout07bf.run import write, get
from experiments.layout07bf.audit import recheck
from tools.layout_use import waiting_test
from tools.layout_units import service_project
from . import OUT, DOC
from .measure import rects, measure
from .survey import neighborhood, aggregate


def inspect(folder):
    record = get(folder / "r01.json")
    c = get(folder / "input.json")
    a, s, paths = recheck(c, record)
    types = {r["id"]: r["type"] for r in a["audit"]["spaces"]}
    shapes = rects(record["floor"]["spaces"])
    physical = [r["id"] for r in a["audit"]["spaces"] if r["room_id"] and r["type"] != "hall"]
    doors = [(d["from_id"], d["to_id"]) for d in a["audit"]["openings"] if d["to_id"]]
    hosts = neighborhood(shapes, types, physical, doors)
    graph = nx.Graph(doors)
    via = {k for k, t in types.items() if t in ("hall", "corridor")}
    bypass = []
    for r in s["records"]:
        view = graph.subgraph((via | {r["clinic"], r["start"]}) - {r["hall"]})
        if nx.has_path(view, r["start"], r["clinic"]):
            bypass.append(r["clinic"])
    dest = {
        (p["role"], p["target"]): (p["length_m"], any(types[k] == "hall" for k in p["route"][1:-1]))
        for p in paths
    }
    units = service_project(c["project"], c["brief"])["waiting_units"]
    capacity = {}
    for unit in units:
        key = unit["hall"]
        sizes = [
            len(waiting_test(key, shapes[key], a["audit"], multiple_walls=flag)["seats"])
            for flag in [False, True]
        ]
        capacity[key] = dict(required=unit["minimum_seats"], single=sizes[0], multi=sizes[1])
        assert sizes[1] >= unit["minimum_seats"]
    opt = get(folder / "options.json")
    keys = [v["candidate"] for v in opt["journal"]["attempts"][:6] if v["status"] == "eligible"]
    selection = [m for m in opt["comparison"] if m["candidate"] in keys]
    common = None
    if selection:
        hit = min(selection, key=lambda m: m["cost"])
        common = {
            k: hit[k]
            for k in (
                "cost",
                "candidate",
                "longest_m",
                "median_m",
                "traffic_share",
                "external_clinics",
                "fit",
                "fill",
            )
        }
    return dict(bypass=bypass, capacity=capacity, early_cost=common, neighborhood=hosts), dest


def pair(task):
    series, k = task
    first, d1 = inspect(OUT / series / k / "07")
    second, d2 = inspect(OUT / series / k / "08")
    comparisons = {}
    for tag in ["staff", "logistics"]:
        ends = sorted(key for key in d1.keys() & d2.keys() if key[0] == tag)
        if not ends:
            continue

        def group(dest):
            return dict(
                median=median(dest[t][0] for t in ends),
                longest=max(dest[t][0] for t in ends),
                via=sum(dest[t][1] for t in ends),
            )

        comparisons[tag] = {"07": group(d1), "08": group(d2), "targets": [t[1] for t in ends]}
    return series, k, {"07": first, "08": second, "matched": comparisons}


KEYS = [
    "program",
    "rooms",
    "instances",
    "attempts",
    "eligible",
    "candidate",
    "elapsed",
    "longest",
    "clinic_longest",
    "row4",
    "row6",
    "third",
    "depth_entropy",
    "orientation_entropy",
    "density",
    "clinical_coverage",
    "mean_faces",
    "graph_cycles",
    "nurses",
    "direct_hall",
    "fit",
    "external_clinics",
    "traffic_share",
    "longest_m",
    "median_m",
    "exterior_approach_m",
    "area_error",
    "shortest_door",
    "equipment",
    "cost",
    "geometry",
]


def report():
    DOC.mkdir(parents=True, exist_ok=True)
    full = {}
    tasks = []
    results = {}
    with (DOC / "pairs.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["series", "case", "engine", *KEYS])
        for s in ["final", "validation", "independent", "replay"]:
            pairs = get(OUT / s / "paired.json")
            results[s] = {}
            for k, p in pairs.items():
                for version, row in p.items():
                    writer.writerow([s, k, version, *[row.get(z) for z in KEYS]])
                if s in ("final", "validation"):
                    tasks.append((s, k))
            if s == "independent":
                continue
            full[s] = {}
            for metric in KEYS[:-1]:
                left, right = [[v[ver][metric] for v in pairs.values()] for ver in ("07", "08")]
                diffs = [b - a for a, b in zip(left, right)]
                full[s][metric] = dict(
                    old=median(left),
                    new=median(right),
                    delta=median(diffs),
                    up=sum(d > 0 for d in diffs),
                    down=sum(d < 0 for d in diffs),
                )
    with ProcessPoolExecutor(max_workers=4) as pool:
        for s, k, p in pool.map(pair, tasks):
            results[s][k] = p
            print(s, k, flush=True)
    for s in ("final", "validation"):
        full[s]["neighborhood"] = {
            v: aggregate([p[v]["neighborhood"] for p in results[s].values()]) for v in ["07", "08"]
        }
    write(OUT / "secondary.json", dict(statistics=full, checks={s: d for s, d in results.items() if d}))
    issued = {}
    for version in ("07", "08"):
        folder = OUT / "final/F" / version
        case = get(folder / "input.json")
        series = []
        for file in sorted(folder.glob("r??.json")):
            rec = get(file)
            rec["units"] = service_project(case["project"], case["brief"])["waiting_units"]
            series.append(dict(rank=file.stem, metrics=rec["metrics"], audit=measure(case, rec)))
        issued[version] = series
    write(OUT / "fifty.json", issued)


def tolerance(record):
    """Join staggered facades as a sensitivity check. Gaps run along the whole wall, not door centres."""
    f = record["floor"]
    geom = rects(f["spaces"])
    types = {r["id"]: r["semantics"]["type"] for r in record["topology"]["instances"]}
    physical = {r["id"] for r in f["spaces"] if r["room_id"] and types[r["id"]] != "hall"}
    from .measure import fronts

    _, _, side = fronts(geom, f["openings"], physical)
    # Group by orientation and the actual supporting line. Count a room once even in overlapping bands.
    lines = {}
    for k, direction in side.items():
        a, b, c, d = geom[k].bounds
        pos = {"N": d, "S": b, "E": c, "W": a}[direction]
        lo, hi = (a, c) if direction in ("N", "S") else (b, d)
        lines.setdefault(direction, []).append((lo, hi, pos, k))

    def ratio(offset, gap):
        counted = set()
        for segments in lines.values():
            for base in {s[2] for s in segments}:
                run = []
                end = None
                for lo, hi, pos, k in sorted(segments):
                    if not (base <= pos <= base + offset + 1e-6):
                        continue
                    if end is not None and lo - end > gap + 1e-6:
                        run = []
                    run.append(k)
                    end = hi if len(run) == 1 else max(end, hi)
                    if len(run) >= 4:
                        counted.update(run)
        return round(len(counted) / len(physical), 4)

    return {f"{o}/{g}": ratio(o, g) for o, g in [(0, 1.2), (0.3, 1.2), (1.2, 1.2), (1.2, 2.6)]}


def robustness():
    data = {}
    for s in ("final", "validation", "replay"):
        data[s] = {}
        for k, row in get(OUT / s / "paired.json").items():
            pair = {e: tolerance(get(OUT / s / k / e / "r01.json")) for e in ("07", "08")}
            assert all(pair[e]["0/1.2"] == row[e]["row4"] for e in pair)
            data[s][k] = pair
    write(OUT / "tolerance.json", data)


if __name__ == "__main__":
    report()
    robustness()
