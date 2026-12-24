"""Activity-based limits shared by the initial and local solver. All coordinates are in dm."""

from math import ceil, floor

from shapely import box, union_all

from .packing import Conflict
from .portals import actual
from .relations import logical


def primary(o, room_hub):
    return actual(room_hub) if room_hub in o.get("integrated", []) else room_hub


def interface_budget(p, o):
    """Necessary contact lengths under the first-solve constraint of one exposed main façade."""
    cfg = o["programme"]
    front = next(h["rooms"] for g in o["groups"] for h in g["hubs"] if h["name"] == "FOY")
    services = sum(
        3.6 if p["rooms"][k]["kind"] in {"registration", "pharmacy_counter"} else 1.9 for k in front
    )
    branches = 2.6 * sum(k == "FOY" for k in o["attach"].values())
    links = 2.9 * len({tuple(sorted(pair)) for pair in o["links"] if "FOY" in pair})
    demand = services + branches + links + (3.5 if o["court_at"] == "FOY" else 0)
    # 2*long + short is maximal at the largest allowed aspect and area.
    cap = cfg["ceiling"]
    long = min((cap * round(100 * cfg["ratio"]) / 100) ** 0.5, cap / cfg["short"])
    available = 2 * long + cap / long + 0.6
    if demand > available + 1e-6:
        raise Conflict(
            "FOY needs more usable frontage than three sides permit; distribute hubs via another node",
            f"need >= {demand:.2f} m",
            f"available <= {available:.2f} m",
            *front,
        )
    return {"required_min_m": round(demand, 2), "available_max_m": round(available, 2)}


def profile(p, o, key):
    key = logical(key)
    c = next((x for x in o["centres"] if x["id"] == key), None)
    if not c:
        return None
    low = c["area"]
    if key == "FOY":
        low = max(low, p.get("minimum_lobby", 0))
        if o.get("programme"):
            a = o["programme"]
            if low >= a["ceiling"]:
                raise Conflict("Analyst and Topology area conflict", key, low, a["ceiling"])
            return low, max(low, a["target"]), a["ceiling"], a["short"], a["ratio"]
    if c["use"] == "hall" and o.get("programme"):
        return low, low, None, max(3.6, low**0.5 * 0.64), 2.5
    return low, low, None, None, None


def constrain(m, p, o, key, dims, area, costs, *, extra=0):
    low, goal, limit, short, ratio = profile(p, o, key)
    m.add(area >= ceil((low + extra) * 100))
    if short:
        for a, b in (dims, dims[::-1]):
            m.add(a >= ceil(10 * short) + 2)
            m.add(100 * (a - 2) <= round(100 * ratio) * (b - 2))
    if limit:
        m.add(area <= floor(100 * limit))
    if o.get("programme"):
        offset = m.new_int_var(0, 10**7, "area_deviation")
        m.add_abs_equality(offset, area - round(100 * goal))
        scaled = m.new_int_var(0, 10**7, "area_cost")
        m.add(10 * scaled >= offset)
        costs.append(scaled)


def direct_rooms(p, o, region, m, var, costs):
    """Rooms may front a centre directly. No phantom access strip or unit envelope."""
    out = {}
    for group in o["groups"]:
        for h in group["hubs"]:
            if h["name"] not in o.get("integrated", []):
                continue
            for k in h["rooms"]:
                r = p["rooms"][k]
                lo = max(
                    ceil(10 * r["short"]) + 2, 36 if r["kind"] in ("registration", "pharmacy_counter") else 0
                )
                hi = floor(10 * r["cap"] / (lo / 10 - 0.2)) + 2
                if hi < lo:
                    raise Conflict("no usable frontage", k)
                dims = [var(lo, hi), var(lo, hi)]
                for a, b in (dims, dims[::-1]):
                    m.add(10 * a <= 23 * b)
                low = ceil(max(r["area"], r.get("minimum", 0)) * 100)
                high = floor(100 * r["cap"])
                if high < low:
                    raise Conflict("room cap below minimum", k)
                area = var(min(low + 18, high), high)
                m.add_multiplication_equality(area, [a - 2 for a in dims])
                costs.extend(dims)
                out[k] = region(k, dims)
    return out


def read_design(p, o, plan, check):
    b = plan["boxes"]
    rooms = p["rooms"]
    hall = b["$hall"]
    dims = [round(hall[i + 2] - hall[i], 2) for i in range(2)]
    hull = union_all([box(*r) for r in b.values()])
    x, y, u, v = hull.bounds
    public = {}
    for c in o["centres"]:
        k = actual(c["id"])
        public[c["id"]] = [c["area"], round(check["clear"][k], 2)]
    fronts = {}
    for k, r in rooms.items():
        if r["kind"] not in {"registration", "pharmacy_counter", "triage"} and k not in o.get(
            "programme", {}
        ).get("front", []):
            continue
        kind = "public" if r["kind"] not in ("registration", "pharmacy_counter") else "window"
        fronts[k] = [logical(d["b"]) for d in plan["doors"] if d["a"] == k and d["kind"] == kind]
    expected = o.get("programme", {}).get("front", [])
    return {
        "centres_min_net": public,
        "hall_axes": dims,
        "hall_ratio": round(max(dims) / min(dims), 3),
        "fronts": fronts,
        "unmet_front": [k for k in expected if "FOY" not in fronts.get(k, [])],
        "extents": [round(u - x, 2), round(v - y, 2)],
        "corners": len(hull.simplify(0.001).exterior.coords) - 1,
        "perimeter_m": round(hull.length, 2),
        "area_fraction": round(hull.area / hull.envelope.area, 3),
    }


def realized_programme(p, o, plan, check):
    data = read_design(p, o, plan, check)
    errors = []
    for c in o["centres"]:
        k = actual(c["id"])
        _, _, cap, short, ratio = profile(p, o, k)
        a, b, u, v = plan["boxes"][k]
        dims = [u - a - 0.2, v - b - 0.2]
        if cap and check["clear"][k] > cap + 0.001:
            errors.append("exceeds programme envelope " + k)
        if short and (min(dims) < short - 0.001 or max(dims) > min(dims) * ratio + 0.001):
            errors.append("hall dimensions " + k)
    w, h = data["extents"]
    if max(w, h) > o["architecture"]["max_aspect"] * min(w, h) + 0.001:
        errors.append("overall aspect")
    for key, direction in o["architecture"]["directions"].items():
        a, b, u, v = plan["boxes"][actual(key)]
        if (u - a - v + b) * (1 if direction == "EW" else -1) < -0.001:
            errors.append("lost orientation " + key)
    return errors + ["unmet arrival interface " + k for k in data["unmet_front"]]
