"""Move a waiting node inside its service catchment and solve compatible room assignments."""

from copy import deepcopy
from math import dist

import networkx as nx

from tools.layout12.compose import passage
from tools.layout15.partition import cost, snap, strip


def split_wait(unit, ledger):
    """Find a shared longitudinal cut through both banks, without moving the rear rail."""
    rows = unit.rows
    g = unit.name
    branch = next(r for r in rows if r["id"] == g + ":branch")
    lo, y, hi, end = branch["box"]
    length = end - y
    banks = [
        sorted(
            [r for r in rows if r.get("sector") == "bank" and (r["box"][0] == 0) == west],
            key=lambda r: r["box"][1],
        )
        for west in [True, False]
    ]
    if min(map(len, banks)) < 2:
        return False
    best = None
    for i in range(-7, 8):
        cut = snap(length / 2 + 0.15 * i)
        positions = {}
        expense = 0
        for side in banks:
            middle = len(side) // 2
            for segment, start, span in ((side[:middle], 0, cut), (side[middle:], y + cut, length - cut)):
                x, _, u, _ = segment[0]["box"]
                loss, parts = strip([ledger[r["key"]] for r in segment], span, [u - x])
                expense += loss
                for r, (width, _) in zip(segment, parts):
                    positions[r["id"]] = [x, start, u, round(start + width, 5)]
                    start = round(start + width, 5)
        if expense < float("inf") and (best is None or expense < best[0]):
            best = expense, cut, positions
    if best is None:
        return False
    _, cut, positions = best
    for r in rows:
        if r.get("sector") == "head":
            x, v, u, z = r["box"]
            r["box"] = [x, round(v + cut, 6), u, round(z + cut, 6)]
        elif r["id"] in positions:
            r["box"] = positions[r["id"]]
            if r["box"][3] <= cut + 1e-6:
                r["via"] = g + ":front"
    branch["box"] = [lo, round(y + cut, 6), hi, end]
    rows.append(passage(g + ":front", g + "前诊廊", (lo, 0, hi, cut)))
    unit.pins = [(x, v) for x, v in unit.pins if v == 0 or v >= end - 0.0001]
    unit.pins.extend((x, v) for x in (0, hi, unit.length) for v in (cut, round(y + cut, 6)))
    return True


def arrange_unit(unit, case, profile, pairs, interior=False):
    """Match functions to frontages, with minimum widths and area bounds as exclusions."""
    g = unit.name
    ledger = {t["key"]: t for t in case["schedule"] if t["group"] == g}
    middle = interior and split_wait(unit, ledger)
    hall = next(r for r in unit.rows if r["kind"] == "hall")
    eligible = [r for r in unit.rows if r.get("sector") == "bank" or r.get("use") in {"exam", "wc"}]
    slots = deepcopy(eligible)
    affinity = {}
    for p in pairs:
        affinity[p["a"], p["b"]] = affinity[p["b"], p["a"]] = p["weight"]
    graph = nx.Graph()
    width = unit.length
    n = case["departments"][g]
    # A short queue for the most specialised consultation. Keep the nurse and therapy access.
    target = min(
        2, round(profile["wait_rate"] * n) + int(any(r.get("use") == "specialist" for r in eligible))
    )
    x0, y0, u0, v0 = hall["box"]
    for i, r in enumerate(eligible):
        t = ledger[r["key"]]
        for j, s in enumerate(slots):
            x, y, u, v = s["box"]
            loss = cost(t, v - y, u - x)
            if loss == float("inf") and i != j:
                continue
            if loss == float("inf"):
                loss = 1
            on_hall = s["via"] == hall["id"]
            patient = r["kind"] == "consultation"
            external = x == 0
            rear = abs(u - width + 2.7) < 0.001
            travel = dist(((x + u) / 2, (y + v) / 2), ((x0 + u0) / 2, (y0 + v0) / 2))
            value = -1.4 * loss + 0.015 * (i == j)
            if patient:
                value += (
                    profile["exterior_rate"] * 0.65 * external
                    + 0.22 * rear
                    - (0.03 if t["use"] == "specialist" else 0.012) * travel
                )
                value += on_hall * ((0.9 if target else -0.75) + 0.45 * (t["use"] == "specialist"))
            elif t["use"] == "exam":
                value += 0.46 * external - 0.018 * travel + 0.5 * on_hall * (target < 2)
            elif t["use"] == "wc":
                value += 0.45 * on_hall * (target == 0) - 0.3 * external - 0.018 * travel
            host = g + ":branch" if s["via"] == g + ":front" else s["via"]
            value += 0.85 * affinity.get((r["id"], host), 0)
            if rear and patient:
                value += 0.4 * affinity.get((r["id"], g + ":side"), 0)
            graph.add_edge(i, j + len(slots), weight=round(value * 10000))
    match = nx.max_weight_matching(graph, maxcardinality=True)
    if len(match) != len(eligible):
        raise ValueError("Incomplete clinic matching: " + g)
    edits = []
    for a, b in sorted(tuple(sorted(e)) for e in match):
        r, s = eligible[a], slots[b - len(slots)]
        if r["box"] != s["box"]:
            edits.append([r["id"], r["via"], s["via"], r["box"], s["box"]])
        r.update(box=s["box"], via=s["via"])
    return {
        "split": middle,
        "changes": edits,
        "hall": hall["id"],
        "on_hall": [r["id"] for r in eligible if r["kind"] == "consultation" and r["via"] == hall["id"]],
        "reference": profile,
    }
