"""Demand, axes and room tolerances. A proposal cannot relax an approved schedule."""

from copy import deepcopy
from math import ceil, sqrt

from tools.layout10.location import domain
from tools.layout12.program import develop, dimensions, evidence


def prepare(request, *, central=False):
    case = develop(request)
    groups = case.get("departments", {})
    if len(groups) < 2 or any(n not in range(4, 9) for n in groups.values()):
        raise ValueError("Expected at least two departments with 4 to 8 consultations each")
    if case.get("floors", 1) < 2 or not case.get("pharmacy", True) or not case.get("imaging"):
        raise ValueError("Expected imaging, pharmacy and public vertical access")
    if case["brief"]["detailed"]:
        raise ValueError("A fixed detailed schedule cannot be reprogrammed")

    site = case["project"]["layout_site"]
    x, y, u, v = domain(case["project"]).bounds
    load = sum(groups.values())
    ratio = max((u - x) / (v - y), (v - y) / (u - x))
    reach = 22 if ratio > 1.45 else 32
    k = 1 if central else min(4, max(1, len(groups) // 2), max(ceil(load / reach), ceil(len(groups) / 5)))
    centres = [{"id": "lobby" if not i else f"hub{i}", "groups": [], "load": 0} for i in range(k)]
    dedicated = [g for a in site["entrance_anchors"] for g in a.get("groups", [])]
    for g in sorted(groups, key=lambda g: (g not in dedicated, -groups[g])):
        chosen = min(centres, key=lambda c: (c["load"], not bool(c["id"] != "lobby" and g in dedicated)))
        chosen["groups"].append(g)
        chosen["load"] += groups[g]
    case["centres"] = centres

    refs = evidence(case["brief"]["use_priors"])
    for j in range(1, k):
        for kind, label in [
            ("registration", "报到收费"),
            ("pharmacy_counter", "取药窗口"),
            ("vertical_core", "电梯厅"),
        ]:
            case["schedule"].append(
                dict(
                    key=f"zone{j}_{kind}",
                    kind=kind,
                    group=f"区域{j}",
                    name=f"区域{j}{label}",
                    count=1,
                    minimum_seats=0,
                    **dimensions(kind, refs),
                )
            )
    for r in case["schedule"]:
        if r["kind"] in {"laboratory", "imaging"} and not case["brief"]["detailed"]:
            r["group"] = "共享医技"
    case["brief"]["rooms"] = sum(r["count"] for r in case["schedule"] if r["kind"] != "hall")
    case["brief"]["net"] = sum(r["count"] * r["area"] for r in case["schedule"])
    case["brief"]["target_gross"] = round((case["brief"]["net"] + case["project"]["lobby_min"]) / 0.64, 2)
    return case


def frames(case, mode):
    """Choose the planning pitch before any room exists. The free control has no lattice."""
    targets = [r["area"] for r in case["schedule"] if r["kind"] == "consultation"]
    x, y, u, v = domain(case["project"]).bounds
    goal = 2 * (sqrt(sum(targets) / len(targets) / 1.12) + 0.16)
    modules = [7.8, 8.1, 8.4]
    # Approximate width of the two-sided service catchment.
    slots = ceil((len(targets) + len(case["centres"]) + 2) / 2)
    limit = max(u - x, v - y)

    def loss(p):
        return abs(goal - p) + max(0, 2 * p * slots - limit) * 0.1

    ranked = sorted(modules, key=loss)
    if mode == "free":
        ranked = [goal]
    elif mode == "fixed":
        ranked = ranked[:1]
    elif mode != "joint":
        raise ValueError("Unknown frame control")
    for p in ranked:
        step = 0 if mode == "free" else 0.15
        width = round(2 * p, 6)
        depth = round(p / 2 + 0.3, 6)
        aisle = round(max(4.5, width - 2 * depth - 2.7), 6)
        yield {
            "mode": mode,
            "pitch": p,
            "width": width,
            "depth": depth,
            "aisle": aisle,
            "front": round(depth + aisle, 6),
            "step": step,
            "service": round(width - depth * 2 - aisle, 6),
            "consultation": round(p / 2, 6),
            "ranking": round(loss(p), 5),
        }


def certify(case, rows):
    """Only editable rows may take a value inside the original interval. Identical clinics stay alike."""
    new = deepcopy(case)
    edits = {}
    byid = {r["id"]: r for r in rows}
    for s in new["schedule"]:
        areas = []
        for j in range(s["count"]):
            key = f"brief:{s['key']}:{j + 1}"
            if key not in byid:
                raise ValueError("Missing task " + key)
            r = byid[key]
            x, y, u, v = r["box"]
            actual = round((u - x - 0.16) * (v - y - 0.16), 5)
            if not s.get("adjustable") and abs(actual - s["area"]) > 0.01:
                raise ValueError("Locked target " + key)
            if not s.get("min_area", s["area"]) - 1e-4 <= actual <= s.get("max_area", s["area"]) + 1e-4:
                raise ValueError(f"{key} {s['name']} outside range {actual}")
            if min(u - x, v - y) - 0.16 < s.get("mindim", 0) - 1e-5:
                raise ValueError("Short side " + key)
            areas.append(actual)
        if max(areas) - min(areas) > 0.001:
            raise ValueError("Inconsistent repeated room " + s["key"])
        target = areas[0] if s.get("adjustable") else s["area"]
        edits[s["key"]] = [s["area"], target]
        s["area"] = target
        for j in range(s["count"]):
            byid[f"brief:{s['key']}:{j + 1}"]["target"] = target
    new["area_changes"] = edits
    new["brief"]["net"] = round(sum(s["area"] * s["count"] for s in new["schedule"]), 4)
    return new
