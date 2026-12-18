"""Mass, partition and network measurements from the issued geometry only."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from statistics import mean, pstdev

import numpy as np
import shapely as sh

from tools.layout12.review_routes import TRANSIT
from tools.layout_design import polygon


def digest(record):
    payload = json.dumps(record, sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()[:20]


def network(plan):
    """Use actual transit openings, permission and arrival roles. No room names or row IDs."""
    nodes = {r["id"]: (r["kind"], r.get("zone") == "back") for r in plan["rooms"] if r["kind"] in TRANSIT}
    interior = {r["id"] for r in plan["rooms"]}
    links = defaultdict(set)
    for door in plan["doors"]:
        if door["kind"] == "window":
            continue
        a, b = door["spaces"]
        if a not in nodes:
            continue
        if b not in interior:
            nodes[b] = ("entry", door["role"])
        if b not in nodes:
            continue
        links[a].add((b, door["role"]))
        links[b].add((a, door["role"]))
    colours = {k: digest(v) for k, v in nodes.items()}
    for _ in range(len(nodes)):
        revised = {k: digest([v, sorted((colours[a], r) for a, r in links[k])]) for k, v in colours.items()}
        stable = len(set(revised.values())) == len(set(colours.values()))
        colours = revised
        if stable:
            break
    return digest(sorted(colours.values()))


def silhouette(mass):
    """48 x 48 cell centres in a centred square, retaining aspect but ignoring size, orientation and mirroring."""
    x, y, u, v = mass.bounds
    samples = ((np.arange(48) + 0.5) / 48 - 0.5) * max(u - x, v - y)
    sh.prepare(mass)
    image = sh.contains_xy(mass, samples[None, :] + (x + u) / 2, samples[:, None] + (y + v) / 2)
    canonical = min(np.packbits(np.rot90(a, k)).tobytes() for a in (image, image.T) for k in range(4))
    return sha256(canonical).hexdigest()[:20]


def shell(case, mass):
    parts = sh.get_parts(mass)
    enclosures = sh.union_all([sh.Polygon(g.exterior) for g in parts])
    inside = enclosures - mass
    outside = mass.convex_hull - enclosures
    fixed = sh.union_all([polygon(v) for v in case.get("project", {}).get("fixed_objects", [])])
    # A closing detects recesses narrower than 1.2 m. Larger open notches are measured separately.
    closed = mass.buffer(0.6, join_style="mitre").buffer(-0.6, join_style="mitre")
    return {
        "form_hash": silhouette(mass),
        "gap_inner_m2": round(inside.area, 6),
        "gap_inner_unfixed_m2": round((inside - fixed).area, 6),
        "gap_outer_m2": round(outside.area, 6),
        "gap_outer_narrow_m2": round(((closed & outside) - fixed).area, 6),
        "holes_count": sum(len(g.interiors) for g in parts),
        "shell_fill": round(mass.area / mass.convex_hull.area, 6),
        "exterior_m": round(enclosures.length, 6),
    }


def contacts(rooms):
    """Opposite axial box faces. Account for staggered room depths and partial shared partitions."""
    starts, ends = defaultdict(list), defaultdict(list)
    partitions = defaultdict(set)
    for r in rooms:
        x, y, u, v = (round(z, 6) for z in r["box"])
        usable = r["kind"] not in TRANSIT
        for ax, lo, hi, start, end in ((0, x, u, y, v), (1, y, v, x, u)):
            starts[ax, lo].append((start, end, usable))
            ends[ax, hi].append((start, end, usable))
    shared = 0
    seams = 0
    for ax, z in ends.keys() & starts.keys():
        left = sorted(ends[ax, z])
        right = sorted(starts[ax, z])
        i = j = 0
        while i < len(left) and j < len(right):
            a, b, ra = left[i]
            c, d, rb = right[j]
            lo, hi = max(a, c), min(b, d)
            if hi - lo > 1e-6:
                shared += hi - lo
                seams += 1
                if ra and rb:
                    partitions[ax].add((z, lo, hi))
            if b <= d:
                i += 1
            if d <= b:
                j += 1
    # Match the nearest pair of opposing partition tips over at most 3.25 m.
    # A single tip cannot count repeatedly against a dense row on the other side.
    counts = Counter()
    for cuts in partitions.values():
        options = []
        for x, _, end in cuts:
            for z, start, _ in cuts:
                if end <= start <= end + 3.25 and abs(x - z) <= 1.25:
                    options.append((abs(x - z), start - end, x, end, z, start))
        seen = set()
        for delta, _, a, b, c, d in sorted(options):
            if (a, b, 1) in seen or (c, d, -1) in seen:
                continue
            seen.update(((a, b, 1), (c, d, -1)))
            counts["matched"] += 1
            counts["aligned"] += int(delta < 1e-5)
            counts["offsets"] += int(1e-5 <= delta < 0.42 - 1e-6)
    return {
        "shared_boundary_m": round(shared, 6),
        "shared_sides": seams,
        "offsets": counts["offsets"],
        "facing_tips": counts["matched"],
        "aligned_tips": counts["aligned"],
        "offset_share": round(counts["offsets"] / counts["matched"], 6) if counts["matched"] else None,
    }


def runs(rooms):
    """Longest contiguous bank sharing at least one common face, even when the opposite face steps."""
    banks = defaultdict(list)
    dimensions = Counter()
    area = []
    for r in rooms:
        if r["kind"] in TRANSIT:
            continue
        x, y, u, v = (round(z, 6) for z in r["box"])
        for axis, a, b, c, d in ((0, x, u, y, v), (1, y, v, x, u)):
            banks[axis, 0, c].append((a, b, r["id"]))
            banks[axis, 1, d].append((a, b, r["id"]))
        x, y, u, v = r["clear"]
        dimensions[tuple(sorted((round(u - x, 1), round(v - y, 1))))] += 1
        area.append((u - x) * (v - y))
    longest = 0
    long_ids = set()
    for bank in banks.values():
        end = None
        current = []
        for lo, hi, key in sorted(bank):
            if end != lo:
                current = []
            current.append(key)
            longest = max(longest, len(current))
            if len(current) == 6:
                long_ids.update(current)
            elif len(current) > 6:
                long_ids.add(key)
            end = hi
    return {
        "longest_row": longest,
        "row6_rooms": len(long_ids),
        "row6_share": round(len(long_ids) / len(area), 6) if area else None,
        "dim_count": len(dimensions),
        "dominant_dim_share": round(max(dimensions.values()) / len(area), 6) if area else None,
        "net_cv": round(pstdev(area) / mean(area), 6) if area else None,
    }


def measure(case, plan, mass=None):
    rows = plan["rooms"]
    if mass is None:
        mass = sh.union_all([sh.box(*r["box"]) for r in rows])
    return shell(case, mass) | contacts(rows) | runs(rows) | {"network_hash": network(plan)}
