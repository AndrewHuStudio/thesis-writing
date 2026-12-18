"""Independent spatial quantities and uncluttered drawing schedules from the issued walls."""

from collections import defaultdict
from itertools import pairwise
from statistics import median

import numpy as np
import shapely as sh

from tools.layout12.review_routes import TRANSIT


def extents(rows, field="box"):
    return [fn(r[field][i] for r in rows) for i, fn in enumerate([min, min, max, max])]


def zone(r):
    kind = r["kind"]
    if kind == "consultation":
        return "门诊诊室"
    if kind == "hall":
        return "分科候诊"
    if kind in {"triage", "nurse_station"}:
        return "分诊护理"
    if kind in {"lobby", "vestibule"} or r["id"] == "pickup":
        return "门厅与集散"
    if kind == "corridor":
        return "后场通道" if r.get("zone") == "back" else "公共交通"
    if r["group"] == "药房" or kind in {"pharmacy", "pharmacy_counter"}:
        return "药事服务"
    if kind in {"examination", "laboratory", "imaging", "treatment", "observation"}:
        return "治疗与医技"
    if kind in {"office", "staff_support"}:
        return "医护工作"
    if kind in {"registration", "service", "toilet"}:
        return "公共服务"
    if kind == "vertical_core":
        return "垂直交通"
    return "后勤设备"


def schedule(plan):
    rows = plan["rooms"]
    cols = [sh.box(*c["box"]) for c in plan.get("grid", {}).get("columns", [])]
    tree = sh.STRtree(cols)
    rooms = {}
    units = defaultdict(list)
    clinical = {r["group"] for r in rows if r["kind"] == "consultation"}
    for r in rows:
        x, y, u, v = r["clear"]
        floor = sh.box(x, y, u, v)
        if floor.area <= 0 or u <= x or v <= y or r["id"] in rooms:
            raise ValueError("Invalid room geometry")
        part = [cols[i] for i in tree.query(floor)]
        area = (floor - sh.union_all(part)).area if part else floor.area
        rooms[r["id"]] = {
            "m": [round(u - x, 6), round(v - y, 6)],
            "sqm": round(area, 6),
            "zone": zone(r),
            "kind": r["kind"],
            "use": r.get("use", r["kind"]),
            "name": r["name"],
            "group": r["group"],
        }
        group = r["group"]
        if group in clinical:
            units[group].append(r)
        elif r["kind"] == "corridor" and ":" in r["id"] and r["id"].split(":")[0] in clinical:
            units[r["id"].split(":")[0]].append(r)
    bounds = list(sh.geometry.shape(plan["solid"]).bounds)
    return {"rooms": rooms, "units": {g: extents(group) for g, group in units.items()}, "outside": bounds}


def straight(plan):
    """Longest straight line in connected public circulation through actual open portals.
    Does not count a gap through a patient room or a closed door. Ignores movable furniture.
    """
    public = {
        r["id"]: r
        for r in plan["rooms"]
        if r["kind"] in {"lobby", "corridor", "vestibule"} and r.get("zone") != "back"
    }
    boxes = [sh.box(*r["box"]) for r in public.values()]
    floor = sh.union_all(boxes) - sh.geometry.shape(plan["solid"])
    floor -= sh.union_all([sh.box(*c["box"]) for c in plan.get("grid", {}).get("columns", [])])
    # Only count full-width passages. Erode by 0.45 m for a 0.90 m stripe.
    floor = floor.buffer(-0.45, join_style="mitre")
    edges = sh.get_coordinates(floor)
    best = (0, None)
    for axis in (0, 1):
        cuts = sorted(set(edges[:, axis]))
        for a, b in pairwise(cuts):
            if b - a < 1e-5:
                continue
            v = (a + b) / 2
            ray = sh.LineString([(v, t) if axis == 0 else (t, v) for t in [-1e5, 1e5]])
            for line in sh.get_parts(floor & ray):
                if line.length > best[0]:
                    best = (line.length, list(line.coords))
    return {"m": round(best[0], 4), "line": best[1]}


def assess(plan):
    data = schedule(plan)
    rooms = data["rooms"]
    fixed = [s for s in rooms.values() if s["kind"] not in TRANSIT]
    clinics = [r["sqm"] for r in fixed if r["kind"] == "consultation"]
    groups = defaultdict(list)
    for row in rooms.values():
        groups[row["use"]].append(row["sqm"])
    areas = [r["sqm"] for r in fixed]
    quant = np.quantile(areas, [0.1, 0.5, 0.9])
    short = lambda k: min(rooms[k]["m"])
    return {
        "space_count": len(rooms),
        "count": len(fixed),
        "clinics": len(clinics),
        "clinic_share": round(len(clinics) / len(fixed), 4),
        "functions": len(groups),
        "categories": len({r["kind"] for r in fixed}),
        "quant": quant.round(3).tolist(),
        "ratio": round(quant[2] / quant[0], 4),
        "distinct_consult": len({round(a, 1) for a in clinics}),
        "median_m2": {k: round(median(v), 3) for k, v in groups.items()},
        "largest_lobby": round(max(v["sqm"] for v in rooms.values() if v["kind"] == "lobby"), 3),
        "lobby_long": round(max(max(v["m"]) for v in rooms.values() if v["kind"] == "lobby"), 3),
        "branch_widths": sorted({short(k) for k in rooms if k.endswith(":branch")}),
        "straight": straight(plan),
    }
