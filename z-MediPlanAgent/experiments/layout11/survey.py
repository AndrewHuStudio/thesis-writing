"""Recover scale-free shape, zoning, circulation and room evidence for Layout11."""

import csv
import json
import platform
from collections import Counter, defaultdict
from hashlib import sha256
from math import dist
from pathlib import Path

import networkx as nx
import numpy as np
import shapely as sh

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout09.survey import DATA, cases

from .survey_access import network, waiting_labels
from .survey_geometry import clusters, contacts, door_spans, runs, shell

OUT = ACCEPTANCE / "layout11/survey"
BINS = {"1-29": (1, 29), "30-60": (30, 60), "61-149": (61, 149), "150+": (150, float("inf"))}
METRICS = (
    "hull_fill",
    "box_fill",
    "branches",
    "independent_cycles",
    "max_served",
    "public_nodes",
    "halls",
    "public_area",
    "room_room_edges",
    "clusters_3",
    "longest_run",
)


def digest(contents):
    return sha256(contents).hexdigest()


def inputs():
    split = json.loads((DATA / "splits.json").read_bytes())
    parts = {k: label for label, keys in split["partitions"].items() for k in keys}
    files = {}

    def checked(name):
        contents = (DATA / name).read_bytes()
        key = digest(contents)
        if key != split["assets_sha256"][name]:
            raise ValueError("Dataset fingerprint mismatch: " + name)
        files[name] = key
        return contents

    manifest = json.loads(checked("manifest.json"))
    reviewed = {
        row["sample_id"]: row
        for row in map(json.loads, checked("access_review/direct_access.jsonl").splitlines())
    }
    semantics = defaultdict(dict)
    for row in map(json.loads, checked("space_semantics.jsonl").splitlines()):
        semantics[row["sample_id"]][row["space_id"]] = row["functional_zone"]
    ids = {s["sample_id"] for s in manifest["samples"]}
    if len(ids) != 110 or ids != set(parts) or ids != set(semantics) or ids != set(reviewed):
        raise ValueError("Inconsistent sample sets")
    info = {
        "dataset": manifest["dataset"],
        "taxonomy": manifest["taxonomy"]["version"],
        "sources": files | {"splits.json": digest((DATA / "splits.json").read_bytes())},
        "program": {
            p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
            for p in [
                ROOT / "experiments/layout09/survey.py",
                *sorted(Path(__file__).parent.glob("survey*.py")),
            ]
        },
        "python": platform.python_version(),
        "shapely": sh.__version__,
        "networkx": nx.__version__,
        "numpy": np.__version__,
        "partition_seed": split["seed"],
    }
    return manifest["samples"], reviewed, semantics, parts, info


def load_case(sample, access, zones):
    for name, source in sample["files"].items():
        contents = (ROOT.parent / source["path"]).read_bytes()
        if digest(contents) != source["sha256"]:
            raise ValueError("Raw source changed: " + source["path"])
        if name == "annotation":
            annotation = json.loads(contents.decode("utf-8-sig"))
    ids = [r["id"] for r in annotation["spaces"]]
    if ids != access["space_ids"] or set(ids) != zones.keys() or len(ids) != len(set(ids)):
        raise ValueError("Inconsistent object IDs: " + sample["sample_id"])
    return annotation


def analyse(sample, access, zones, split):
    data = load_case(sample, access, zones)
    parts, geoms, gardens, unit = cases(data["spaces"])
    types = {r["id"]: r["type"] for r in parts}
    shapes = dict(zip(types, geoms, strict=True))
    rooms = {r["id"] for r in parts if r["level"] == "room"}
    graph = nx.Graph()
    graph.add_nodes_from(types)
    graph.add_edges_from((a, b) for a, b in access["access"] if a in types and b in types)
    morphology = shell(shapes, gardens, unit)
    outline = morphology["0.05"]
    waits = waiting_labels(parts)
    flow = network(graph, types, rooms, set(waits))
    main = flow["public_nodes"]
    for node in main:
        poly = shapes[node["id"]]
        node["area_u2"] = round(poly.area / unit**2, 4)
        node["xy_px"] = list(poly.centroid.coords[0])
    walls = contacts(shapes, unit)
    components, links = clusters(graph, shapes, zones, walls)
    doors = door_spans(data["relations"], graph, shapes, types, rooms, unit)
    contiguous = runs(doors, shapes, unit)
    modes = Counter("+".join(m) or "unknown" for m in flow["consultation_modes"].values())
    hops = flow["waiting_hops"]
    public = {p["id"] for p in main}
    halls = {k for k in public if types[k] == "hall"}
    total_area = sum(g.area for g in geoms)
    size = next(label for label, (lo, hi) in BINS.items() if lo <= len(rooms) <= hi)
    stats = {
        "id": sample["sample_id"],
        "category": sample["sample_class"],
        "split": split,
        "status": sample["classification_status"],
        "size": size,
        "objects": len(data["spaces"]),
        "rooms": len(rooms),
        "unknown_type": Counter(types.values())["unknown"],
        "u_px": round(unit, 6),
        "access": len(access["access"]),
        "indoor_access": graph.size(),
        "axis_nodes": len(flow["axis"]["path"]),
        "side_components": flow["axis"]["side_components"],
        "unknown_zone": sum(zones[k] == "unknown" for k in types),
        "main_share": outline["main_share"],
        "hull_fill": outline["hull_fill"],
        "box_fill": outline["box_fill"],
        "lobes_1u": outline["lobes"]["1.0"],
        "major_holes": outline["major_holes"],
        "courtyards": sum(g["type"] == "courtyard" for g in gardens),
        "landscape": sum(g["type"] == "landscape" for g in gardens),
        "enclosed_landscape": outline["enclosed_landscape"],
        "enclosed_named": outline["enclosed_named"],
        "clusters_3": sum(len(c["members"]) >= 3 for c in components),
        "observed_zone_links": len(links),
        "halls": len(halls),
        "public_nodes": len(public),
        "public_area": round(sum(shapes[k].area for k in sorted(public)) / total_area, 6),
        "hall_area": round(sum(shapes[k].area for k in sorted(halls)) / total_area, 6),
        "mixed_neighbourhoods": sum(
            p["near_clinic"] > 0 and p["near_work"] > 0 and p["near_support"] > 0 for p in main
        ),
        "mixed_waiting": sum(
            p["near_clinic"] > 0
            and p["near_work"] > 0
            and p["near_support"] > 0
            and p["near_waiting"] > 0
            for p in main
        ),
        "cut_vertices": sum(p["cut_vertex"] for p in main),
        "waiting": len(waits),
        "clinics": len(hops),
        "direct_wait": sum(t == 1 for t in hops.values()),
        "via_public": sum(t is not None and t >= 2 for t in hops.values()),
        "undetermined": sum(t is None for t in hops.values()),
        "known_modes": len(modes) - int("unknown" in modes),
        "wall_proxy": len(walls),
        "wall_with_link": sum(graph.has_edge(i, j) for i, j in walls),
        "wall_labels": sum(r["type"] == "shared_wall" for r in data["relations"]),
        "door_marks": sum(
            o["kind"] == "door"
            for r in data["relations"]
            if r["type"] == "access"
            for o in r.get("openings", [])
        ),
        "measured_doors": len(doors),
        "distinct_sides": len({p["side"] for p in doors}),
        "longest_run": max(contiguous, default=None),
        **{k: flow[k] for k in ("branches", "independent_cycles", "max_served", "room_room_edges")},
    }
    return {
        "stats": stats,
        "image": sample["files"]["image"]["path"],
        "morphology": morphology,
        "flow": flow,
        "waiting_labels": waits,
        "clinical_patterns": modes,
        "types": types,
        "door_spans": doors,
        "runs": contiguous,
        "zone_clusters": components,
        "links": links,
        "contact_proxies": walls,
    }


def quantiles(values):
    return np.round(np.percentile(values, (25, 50, 75)), 5).tolist() if values else None


def describe(rows):
    data = [r["stats"] for r in rows]
    return {
        "n": len(data),
        "ids": [r["id"] for r in data],
        "totals": {
            k: sum(r[k] for r in data)
            for k in (
                "rooms",
                "objects",
                "access",
                "halls",
                "waiting",
                "clinics",
                "direct_wait",
                "via_public",
                "undetermined",
                "courtyards",
                "enclosed_named",
                "door_marks",
                "measured_doors",
                "wall_proxy",
                "wall_with_link",
                "wall_labels",
                "unknown_zone",
                "enclosed_landscape",
                "landscape",
            )
        },
        "positive_plans": {
            k: sum(r[k] > 0 for r in data)
            for k in (
                "courtyards",
                "major_holes",
                "enclosed_named",
                "waiting",
                "clinics",
                "direct_wait",
                "via_public",
                "mixed_neighbourhoods",
                "mixed_waiting",
                "branches",
                "independent_cycles",
                "cut_vertices",
                "room_room_edges",
            )
        },
        "quartiles": {
            k: quantiles([r[k] for r in data if r[k] is not None])
            for k in (*METRICS, "axis_nodes", "side_components")
        },
    }


def local_patterns(rows):
    """Pool events separately from per-plan paired observations."""
    doors = defaultdict(list)
    paired = defaultdict(list)
    modes = Counter()
    for row in rows:
        modes.update(row["clinical_patterns"])
        for door in row["door_spans"]:
            doors[row["types"][door["room"]]].append(door)
        largest = {}
        for group in row["zone_clusters"]:
            key = group["zone"]
            if key not in largest or group["area_share"] > largest[key]["area_share"]:
                largest[key] = group
        # Compare largest patches only where both are observed and the annotation is coherent.
        if row["stats"]["main_share"] < 0.9 or "Z02" not in largest:
            continue
        base = largest["Z02"]
        for zone, other in largest.items():
            if zone == "Z02":
                continue
            pair = {base["id"], other["id"]}
            paired[zone].append(
                {
                    "id": row["stats"]["id"],
                    "centroid_distance": round(dist(base["xy"], other["xy"]), 6),
                    "area_02": base["area_share"],
                    "area_other": other["area_share"],
                    "access": sum(count for a, b, count in row["links"] if pair == {a, b}),
                }
            )
    return {
        "patterns": modes,
        "paired_with_z02": paired,
        "doors": {
            key: {
                "n": len(group),
                "frontage_u": quantiles([d["frontage_u"] for d in group]),
                "depth_u": quantiles([d["depth_u"] for d in group]),
                "ratio": quantiles([d["depth_u"] / d["frontage_u"] for d in group]),
            }
            for key, group in sorted(doors.items())
        },
    }


def calibrate(rows):
    """Compare a pooled reference to conditional medians. No GCN refit or tuning."""
    train = [r for r in rows if r["stats"]["split"] == "train" and r["stats"]["main_share"] >= 0.9]
    pool = describe(train)
    bins = {k: describe([r for r in train if r["stats"]["size"] == k]) for k in BINS}
    holdout = [
        r["stats"] for r in rows if r["stats"]["split"] != "train" and r["stats"]["main_share"] >= 0.9
    ]
    errors = {}
    for metric in METRICS:
        valid = [r for r in holdout if r[metric] is not None]
        errors[metric] = {
            "n": len(valid),
            "pooled_mae": round(
                sum(abs(r[metric] - pool["quartiles"][metric][1]) for r in valid) / len(valid), 5
            ),
            "by_size_mae": round(
                sum(abs(r[metric] - bins[r["size"]]["quartiles"][metric][1]) for r in valid) / len(valid),
                5,
            ),
        }
    return {"train": pool, "bins": bins, "holdout_ids": [r["id"] for r in holdout], "errors": errors}


def main():
    samples, reviewed, semantics, parts, info = inputs()
    rows = []
    for sample in samples:
        key = sample["sample_id"]
        rows.append(analyse(sample, reviewed[key], semantics[key], parts[key]))
    summary = {
        category: describe([r for r in rows if category in (r["stats"]["category"], "all")])
        for category in ("all", "A", "B", "C")
    }
    output = {
        "evidence": {"info": info, "rows": rows},
        "summary": summary,
        "local": local_patterns(rows),
        "priors": dict(info=info, **calibrate(rows)),
    }
    OUT.mkdir(exist_ok=True, parents=True)
    for name, result in output.items():
        data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
        (OUT / f"{name}.json").write_text(data + "\n", encoding="utf-8")
    with (OUT / "plans.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]["stats"]))
        writer.writeheader()
        writer.writerows(r["stats"] for r in rows)
    print(summary["all"])


if __name__ == "__main__":
    main()
