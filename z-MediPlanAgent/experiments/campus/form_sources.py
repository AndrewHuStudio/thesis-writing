"""Observable wall and service relationships. Geometry is in image coordinates, never in metres."""

from collections import Counter, defaultdict
from hashlib import sha256
from statistics import median, quantiles
import json
import sys

from shapely import Polygon, union_all, make_valid
from core.workspace import ACCEPTANCE, ROOT
from .scale_run import local_env, offline, write, load

ROOT07 = ACCEPTANCE / "07-1223"
ORIGINAL = ACCEPTANCE / "06-1223"
OBSERVED = ("02", "72", "103", "110")


def rounded(v):
    if not v:
        return None
    return [round(x, 3) for x in quantiles(v, n=4, method="inclusive")] if len(v) > 1 else [round(v[0], 3)] * 3


def spans(poly):
    coords = list(poly.minimum_rotated_rectangle.exterior.coords)
    return sorted([sum((u - v) ** 2 for u, v in zip(a, b)) ** 0.5 for a, b in zip(coords, coords[1:3])])


def axis_support(shapes, unit):
    """Estimate co-linearity from repeated wall coordinates. Not structural column inference."""
    edges = [[], []]
    for poly in shapes:
        if poly.geom_type != "Polygon":
            continue
        for a, b in zip(poly.exterior.coords, list(poly.exterior.coords)[1:]):
            for j in (0, 1):
                if abs(a[j] - b[j]) <= unit * 0.04 and abs(a[1 - j] - b[1 - j]) >= 0.55 * unit:
                    edges[j].append((a[j] + b[j]) / 2)
    levels = []
    for axis in edges:
        lines = []
        for v in sorted(axis):
            if not lines or v - lines[-1][0] > 0.09 * unit:
                lines.append([])
            lines[-1].append(v)
        levels.append([round(median(line), 2) for line in lines if len(line) >= 3])
    return levels


def sample(entry):
    src = entry["files"]["annotation"]
    f = ROOT.parent / src["path"]
    digest = sha256(f.read_bytes()).hexdigest()
    if digest != src["sha256"]:
        raise ValueError(entry["sample_id"])
    record = load(f)
    types = {s["id"]: s["type"] for s in record["spaces"]}
    polys = {}
    for s in record["spaces"]:
        if s["type"] in {"landscape", "courtyard"} or len(s.get("polygon_px", [])) < 3:
            continue
        poly = make_valid(Polygon(s["polygon_px"]))
        if poly.area > 0:
            polys[s["id"]] = poly
    dims = {k: spans(v) for k, v in polys.items()}
    rooms = [k for k in dims if types[k] not in {"hall", "corridor", "vestibule", "entrance"}]
    unit = median(dims[k][0] for k in rooms or dims)
    consult = [b / a for k, (a, b) in dims.items() if types[k] == "consultation"]
    shell = (
        union_all(list(polys.values()))
        .buffer(unit * 0.045, join_style="mitre")
        .buffer(-unit * 0.045, join_style="mitre")
    )
    pieces = [shell] if shell.geom_type == "Polygon" else list(shell.geoms)
    main = max(pieces, key=lambda t: t.area).simplify(0.06 * unit)
    bars = defaultdict(set)
    for e in record["relations"]:
        if e["type"] != "access":
            continue
        for u, v in [(e["source"], e["target"]), (e["target"], e["source"])]:
            if u in polys and v in rooms and types[u] in ("hall", "corridor"):
                bars[u].add(v)
    groups = []
    for k, items in bars.items():
        if len(items) < 3:
            continue
        depth, length = spans(union_all([polys[u] for u in sorted(items | {k})]))
        groups.append(
            dict(
                node=k,
                count=len(items),
                depth_in_room_widths=round(depth / unit, 3),
                length_in_room_widths=round(length / unit, 3),
            )
        )
    repeated = axis_support(polys.values(), unit)
    return dict(
        id=entry["sample_id"],
        series=entry["sample_class"],
        digest=digest,
        spaces=len(types),
        unit_px=round(unit, 3),
        covered_polygons=len(polys),
        explicit_voids=[k for k, v in types.items() if v in ("courtyard", "landscape")],
        entry_nodes=[k for k, v in types.items() if v == "entrance"],
        consultation_aspects=rounded(consult),
        aligned_walls_px=repeated,
        groups=groups,
        major_shell_px=[list(pt) for pt in main.exterior.coords],
        primary_fraction=round(max(t.area for t in pieces) / shell.area, 3),
        components=len(pieces),
    )


def extract():
    manifest = load(ROOT.parent / "m-MediGraph/datasets/manifest.json")
    evidence = [sample(rec) for rec in manifest["samples"]]
    assert len({s["id"] for s in evidence}) == manifest["sample_count"] == 110
    stats = {}
    for series in ("A", "B", "C", "all"):
        rows = [s for s in evidence if series == "all" or series == s["series"]]
        aspects = [s["consultation_aspects"][1] for s in rows if s["consultation_aspects"]]
        bands = [median(g["depth_in_room_widths"] for g in s["groups"]) for s in rows if s["groups"]]
        stats[series] = dict(
            n=len(rows),
            consult_count=len(aspects),
            consult=rounded(aspects),
            groups_count=len(bands),
            depth=rounded(bands),
            outdoor=sum(bool(s["explicit_voids"]) for s in rows),
            recurrent_axes=rounded([sum(len(t) for t in s["aligned_walls_px"]) for s in rows]),
        )
    return dict(
        status="Annotation proxies. No surveyed dimensions or column locations.", stats=stats, samples=evidence
    )


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    result = extract()
    name = sys.argv[1] if len(sys.argv) > 1 else "sources"
    if not name.isalnum():
        raise ValueError(name)
    write(ROOT07 / (name + ".json"), result)
    print(result["stats"])
