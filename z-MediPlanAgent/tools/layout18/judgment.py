"""Measured design tradeoffs. Never pass an infeasible design into a vote."""

from math import dist
from statistics import mean

import shapely as sh

from .geometry import exposure


def measure(r):
    f = r["facts"]
    visits = r["review"]["journeys"]
    entries = r["clearance"]["entries"]
    exterior = {}
    detours = {}
    for k, a in entries.items():
        path = sh.LineString(a["approach"])
        exterior[k] = path.length
        detours[k] = path.length - dist(path.coords[0], path.coords[-1])
    patients = visits["routes"]["patient"]
    outside = mean(exterior[t["stops"][0]] + exterior[t["stops"][-1]] for t in patients)
    urgent = max(
        (exterior[t["stops"][0]] + t["length_m"] for t in visits["routes"].get("emergency", [])), default=0
    )
    view = exposure(r["plan"])["by_use"]["consultation"]
    return dict(
        total=round(f["walks_m"] + outside, 2),
        urgent=round(urgent, 2),
        detour=round(max(detours[t["stops"][0]] for t in patients), 2),
        staff_wait=f["staff_wait"],
        staff_overlap=f["staff_cross_m"],
        waste_public=f["waste_public"],
        clean_pairs=f["clean_dirty"].get("pairs", 0),
        supply=visits["summary"]["logistics"]["through_public"],
        blind=view["count"] - view["open"],
        straight=f["straight_m"],
        share=f["circulation"],
        fissure=round(f["fissure_m2"] + f["residual_m2"], 2),
        service=f["services_m"],
    )


def compare(base, candidate):
    if candidate is None:
        return {"adopt": False, "reason": "failed_checks"}
    if base is None:
        return {"adopt": True, "reason": "first_verified"}
    delta = {k: round(candidate[k] - base[k], 5) for k in base}
    limits = dict(
        total=4,
        urgent=8,
        staff_wait=0,
        clean_pairs=0,
        waste_public=0,
        blind=0,
        straight=3,
        share=0.004,
        detour=3,
        staff_overlap=4,
        supply=1,
        fissure=1,
        service=3,
    )
    gains = [k for k, d in delta.items() if d < -limits[k]]
    losses = [k for k, d in delta.items() if d > limits[k]]
    guard = [k for k in ("waste_public", "clean_pairs", "staff_wait") if delta[k] > 0]
    if delta["waste_public"] < 0:
        guard = []
    if delta["total"] > max(15, 0.09 * base["total"]) or delta["urgent"] > 35:
        guard.append("access")
    if delta["share"] > 0.025 or delta["blind"] > max(2, 0.25 * base["blind"]):
        guard.append("space")
    essential = ["waste_public", "staff_wait", "total", "blind", "straight", "share", "clean_pairs"]
    improved = [k for k in essential if k in gains]
    worse = [k for k in essential if k in losses]
    better = len(improved) > len(worse) or (
        len(improved) == len(worse) and (len(gains) > len(losses) or delta["total"] < -10)
    )
    # Treat public waste traffic first; a route which saves 50+ m still needs a clinical safeguard.
    if delta["waste_public"] < 0:
        better = True
        guard = [k for k in guard if k != "space"]
    if delta["total"] < -50 and delta["urgent"] <= 10 and not guard:
        better = True
    return {
        "adopt": bool(not guard and better),
        "gains": gains,
        "losses": losses,
        "veto": guard,
        "delta": delta,
        "reason": "paired_review",
    }


def diagnose(result):
    j = result["review"]["journeys"]
    m = result["objectives"]
    rooms = {r["id"]: r for r in result["plan"]["rooms"]}
    affected = [
        t["target"] for t in j["routes"]["staff"] if any(rooms[k]["kind"] == "hall" for k in t["rooms"])
    ]
    recommendations = []
    if affected:
        recommendations.append(["layout", "move_staff_face", affected])
    if m["blind"]:
        recommendations.append(
            ["layout", "reverse_exposed_side", result["exposure"]["by_use"]["consultation"]["missing"]]
        )
    if m["waste_public"] or m["clean_pairs"]:
        recommendations.append(
            ["topology", "separate_handoff", [t["target"] for t in j["routes"]["waste"]]]
        )
    if m["straight"] > 45 or m["share"] > 0.42:
        recommendations.append(
            ["layout", "share_or_turn_gallery", result["review"]["metrics"]["straight"]["line"]]
        )
    if m["detour"] > 5 or result["facts"]["main_approach_m"] > 30:
        recommendations.append(["layout", "reorient_arrival", list(result["clearance"]["entries"])])
    return recommendations
