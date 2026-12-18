"""Solve two facing room sets for a common frontage length and exact individual net areas."""

from itertools import product
from math import log, sqrt

T = 0.16
NODES = {"triage", "nurse_station", "service"}


def divide(rows, refs, variant):
    """Estimate frontage from measured proportions; explore swaps across opposing work sides."""
    for r in rows:
        evidence = refs.get("rooms", {}).get(r["kind"], {})
        supported = evidence.get("support", {}).get("aspect", [0, 0])[1] >= 5
        ratio = min(1.7, max(0.75, evidence.get("aspect") or 1.24)) if supported else 1.24
        r["preferred_front"] = round(sqrt(r["target"] / ratio), 3)

    def bounds(items):
        # Every side runs the full length. d = sum(A) / (L - n*t).
        area = sum(v["target"] for v in items)
        length = sum(v["preferred_front"] + T for v in items)
        min_depth = max(v["mindim"] for v in items)
        max_depth = min(v["target"] / v["mindim"] for v in items)
        return (
            area / max_depth + len(items) * T,
            area / min_depth + len(items) * T,
            area,
            length,
            len(items) * T,
        )

    def fit(pair):
        spec = [bounds(q) for q in pair]
        low, high = max(t[0] for t in spec), min(t[1] for t in spec)
        if low > high:
            return None
        lp = sum(t[3] for t in spec) / 2
        factor = (0.91, 1.03, 0.78, 1.17)[variant % 4]
        length = max(low, min(high, lp * factor))
        result, cost = [], 0.0
        for items, (_, _, area, _, thickness) in zip(pair, spec):
            depth = area / (length - thickness)
            for r in items:
                front = r["target"] / depth
                cost += log(front / r["preferred_front"]) ** 2
                if r["kind"] in NODES:
                    cost += max(0, 3.3 - front) ** 2
            result.append((items, depth + T, length))
        return cost + 0.04 * abs(length - lp), result

    sorted_rows = sorted(rows, key=lambda r: -r["target"])
    pair = ([], [])
    for r in sorted_rows:
        min(pair, key=lambda side: sum(v["preferred_front"] for v in side)).append(r)
    if not all(pair):
        raise ValueError("Insufficient functions for paired service fronts")
    layouts = [pair]
    for a, b in [pair, pair[::-1]]:
        for item in a:
            if len(a) > 1:
                layouts.append(([r for r in a if r != item], b + [item]))
    a, b = pair
    for i, j in product(range(len(a)), range(len(b))):
        layouts.append(([*a[:i], b[j], *a[i + 1 :]], [*b[:j], a[i], *b[j + 1 :]]))
    # Partition by preferred depths where a diagnostic device conflicts with small support rooms.
    ordered = sorted(rows, key=lambda r: r["target"] / r["preferred_front"])
    for i in range(1, len(ordered)):
        layouts.append((ordered[:i], ordered[i:]))
    options = [v for trial in layouts if (v := fit(trial))]
    if not options:
        raise ValueError("No common clinical frontage meeting clear dimensions")
    result = min(options, key=lambda x: x[0])[1]
    if variant % 3 == 1:
        result.reverse()
    for items, _, _ in result:
        items.sort(
            key=lambda r: (
                r["kind"] not in NODES,
                (r["kind"] == "consultation") == bool(variant % 2),
                r.get("model_rank", 1),
                -r["target"],
            )
        )
    return result


def pocket(rows, hall, refs, variant, minimum_width=0):
    """Fit a broad waiting head, front work points and a narrower clinical branch."""
    stations = [r for r in rows if r["kind"] in NODES]
    sanitary = [r for r in rows if r["kind"] == "toilet"]
    if not stations or not sanitary:
        return None
    a = [stations[0], sanitary[0]]
    targets = [r for r in rows if r["kind"] in {"treatment", "examination", "imaging", "laboratory"}]
    valid = []
    for opposite in targets:
        b = [opposite]
        rest = [r for r in rows if r not in a + b]
        if len(rest) < 4:
            continue
        try:
            banks = divide(rest, refs, variant)
        except ValueError:
            continue
        total = max(minimum_width, banks[0][1] + banks[1][1] + 3.27)
        groups = (a, [hall], b)

        def widths(length, groups=groups):
            return [sum(r["target"] for r in side) / (length - T * len(side)) + T for side in groups]

        low, high = 3.9, 14.5
        for _ in range(28):
            mid = (low + high) / 2
            if sum(widths(mid)) > total:
                low = mid
            else:
                high = mid
        depth = high
        parts = widths(depth)
        if abs(sum(parts) - total) > 1e-5 or parts[1] < 4.9:
            continue
        if parts[1] < total - banks[0][1] - banks[1][1] + 1.05:
            continue
        if 2 * int((depth - T - 3.03) / 0.67) < max(1, hall["minimum_seats"]):
            continue
        if any(
            min(w - T, r["target"] / (w - T)) < r["mindim"] for w, group in zip(parts, groups) for r in group
        ):
            continue
        loss = abs(parts[1] / depth - 1.1) + 0.1 * abs(parts[0] - parts[2])
        if variant % 2:
            pairs = [(a, parts[0]), (b, parts[2])]
        else:
            pairs = [(b, parts[2]), (a, parts[0])]
        valid.append((loss, (banks, depth, pairs, parts[1])))
    return min(valid, key=lambda v: v[0])[1] if valid else None
