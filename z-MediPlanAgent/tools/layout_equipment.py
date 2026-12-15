"""Additional 02E/F equipment diagnostics. These do not substitute for a use brief."""

from itertools import combinations
from math import dist

from shapely import LineString, box, union_all

# Reference footprint (short/long), minimum test opening, activity or equipment block.
PROBES = {
    "nurse_station": (3, 3.5, 0.92, 2.4, 1.6),
    "sample": (2.8, 3.3, 1.2, 2.1, 1.9),
    "ultrasound": (2.8, 5.05, 1.4, 2.7, 2.5),
    "laboratory": (3.65, 6.9, 1.2, 3.5, 1.95),
    "pharmacy_counter": (2.15, 4.2, 0.92, 3.4, 1.8),
    "toilet": (1.8, 3.0, 1.2, 1.8, 1.5),
    "sterile_supply": (2.8, 3, 0.92, 2.1, 1.6),
    "waste_handling": (2.4, 4.2, 0.92, 2.1, 1.6),
    "building_services": (2.1, 2.85, 0.92, 1.8, 1.4),
    "medication_preparation": (2.8, 3, 0.92, 2, 1.5),
    "storage": (2.8, 3, 0.92, 2.1, 1.6),
}


def probe(poly, doors, kind):
    """Lower-depth check. No claim of a full clinical layout."""
    if not doors or not poly.equals(poly.envelope):
        return None
    small, large, opening, w, h = PROBES[kind]
    x, y, u, v = poly.bounds
    if (
        min(u - x, v - y) < small - 1e-6
        or max(u - x, v - y) < large - 1e-6
        or min(dist(*r["segment"]) for r in doors) < opening - 1e-6
    ):
        return None
    keep = union_all([LineString(r["segment"]).buffer(1.2, cap_style="flat") & poly for r in doors])
    for a, b in ((w, h), (h, w)):
        for i, j in ((x, y), (x, v - b), (u - a, y), (u - a, v - b)):
            test = box(i, j, i + a, j + b)
            if not poly.buffer(1e-7).covers(test) or (keep & test).area > 1e-7:
                continue
            rec = dict(block=test.bounds, approach_m2=keep.area)
            if kind == "toilet":
                available = (poly - test).buffer(-0.75 + 1e-6)
                if available.is_empty:
                    continue
                rec["turn_center"] = list(available.representative_point().coords[0])
            return rec
    return None


def station(witness, room):
    """Horizontal openings. A wall-mounted basin between the two activity rectangles."""
    if witness is None:
        return None
    x, y, u, v = room.bounds
    lane, bed, desk = (box(*witness[k]) for k in ("lane", "bed", "desk"))
    if abs(lane.bounds[3] - lane.bounds[1] - (v - y)) > 1e-6:
        return None
    mid = (bed.bounds[3] + desk.bounds[1]) / 2
    if bed.centroid.x > lane.centroid.x:
        basin = box(u - 0.45, mid - 0.3, u, mid + 0.3)
        service = box(lane.bounds[2], mid - 0.4, u - 0.45, mid + 0.4)
    else:
        basin = box(x, mid - 0.3, x + 0.45, mid + 0.3)
        service = box(x + 0.45, mid - 0.4, lane.bounds[0], mid + 0.4)
    zones = [lane, bed, desk, basin, service]
    if service.area < 0.80 * 0.80 - 1e-6 or not all(room.buffer(1e-7).covers(g) for g in zones):
        return None
    if any((a & b).area > 1e-7 for a, b in combinations(zones, 2)):
        return None
    return witness | dict(basin=basin.bounds, washing=service.bounds)


def equipment(rooms, types, doors):
    rows = {}
    for key, kind in types.items():
        if kind not in PROBES:
            continue
        hosts = [{"segment": d["segment_m"]} for d in doors if key in (d["from_id"], d["to_id"])]
        if not hosts or not rooms[key].equals(rooms[key].envelope):
            rows[key] = {"kind": kind, "status": "not_evaluated"}
        else:
            witness = probe(rooms[key], hosts, kind)
            rows[key] = {"kind": kind, "status": "passed" if witness else "failed", "witness": witness}
    return rows
