"""Partition continuous bearing strips by marginal cost on the 150 mm planning module."""

from itertools import pairwise, permutations
from math import ceil

from tools.layout12.compose import passage, placed

STEP = 0.15


def snap(n):
    return round(STEP * round(n / STEP), 6)


def bound(x, a, b):
    return max(a, min(x, b))


def room(s, box, via=None, back=False, **kwargs):
    spec = {k: s[k] for k in ("key", "group", "kind", "name", "use", "sector", "desired", "minimum_seats")}
    return placed(
        dict(spec, id="brief:" + s["key"] + ":1", target=s["area"]),
        box,
        via=via,
        zone="back" if back else "public",
        **kwargs,
    )


def cost(s, width, depth):
    a, b = width - 0.16, depth - 0.16
    area = a * b
    if not (s["min_area"] + 0.05 <= area <= s["max_area"] and min(a, b) >= s["mindim"]):
        return float("inf")
    ratio = max(a / b, b / a)
    return (area / s["desired"] - 1) ** 2 + 0.14 * (ratio / s["aspect"] - 1) ** 2


def strip(items, length, depths):
    # Dynamic programming over consumed modules. A fixed rear line can have stepped outer walls.
    capacity = round(length / STEP)
    active = {0: (0, [])}
    for i, s in enumerate(items):
        table = {}
        for w in range(ceil((s["mindim"] + 0.16) / STEP), capacity + 1):
            score, d = min((cost(s, w * STEP, d), d) for d in depths)
            if score < float("inf"):
                table[w] = (score, d)
        nxt = {}
        for k, (total, parts) in active.items():
            for w, (score, d) in table.items():
                end = k + w
                if end > capacity:
                    break
                if i == len(items) - 1 and end != capacity:
                    continue
                v = total + score
                if end not in nxt or v < nxt[end][0]:
                    nxt[end] = (v, parts + [(snap(w * STEP), d)])
        active = nxt
    return active.get(capacity, (float("inf"), []))


def ordered(items, edge):
    # Co-zone access and distance from the entrance are soft priors only.
    def loss(order):
        adj = sum(
            a["basis"]["affinity"].get(b["kind"], 0) + b["basis"]["affinity"].get(a["kind"], 0)
            for a, b in pairwise(order)
        )
        return (
            sum((len(order) - i) * a["basis"]["entry"] for i, a in enumerate(order))
            - 0.24 * adj
            - 1.5 * (order[0]["use"] == edge)
        )

    return min(permutations(items), key=loss)


def banks(tasks, front, width, service):
    # Balance two independent frontages, preserving a common end wall and a through route.
    sides = [[], []]
    for s in sorted(tasks, key=lambda x: -x["desired"]):
        choices = [
            (sum(t["desired"] for t in items), i)
            for i, items in enumerate(sides)
            if len(items) < len(tasks) // 2
        ]
        sides[min(choices)[1]].append(s)
    left, right = [sorted(rows, key=lambda t: t["basis"]["entry"]) for rows in sides]
    depth = round(width - front - service, 6)
    best = None
    for d in [4.95, 5.25, 5.55, 5.85, 6.15]:
        if not 3.0 <= front - d <= 4.25:
            continue
        ideal = (
            sum(s["desired"] / (z - 0.16) + 0.16 for z, items in [(d, left), (depth, right)] for s in items)
            / 2
        )
        for delta in (-0.45, -0.15, 0.15, 0.45, 0.75, 1.05):
            length = snap(ideal + delta)
            a, wa = strip(left, length, [d])
            b, wb = strip(right, length, [depth])
            score = a + b + 0.03 * (front - d - 3.45) ** 2
            if wa and wb and (best is None or score < best[0]):
                best = score, d, length, wa, wb
    if best is None:
        raise ValueError("Two-sided clinical frontage infeasible")
    _, d, length, wa, wb = best
    return d, length, list(zip(left, wa)), list(zip(right, wb))


def ward(g, items, w, variant):
    service = 2.7
    front = snap(w * 0.56)
    w - front - service
    left = snap(front - 4.8)
    data = {t["use"]: t for t in items if t["sector"] == "head"}
    wait = data["waiting"]
    h = snap(bound(wait["desired"] / (front - left - 0.16) + 0.16, 7.8, 9.15))
    h = max(h, 0.15 * ceil((3.25 + 0.67 * ceil(wait["minimum_seats"] / 2)) / 0.15))
    d, length, west, east = banks([t for t in items if t["sector"] == "bank"], front, w, service)
    y = length if variant else 0
    yb = 0 if variant else h
    top = h + length
    rail = top + 2.7
    hall = room(wait, (left, y, front, y + h), axis=1, sign=1)
    line = g + ":branch"
    rooms = [
        hall,
        passage(line, g + "诊廊", (d, yb, front, yb + length)),
        passage(g + ":side", g + "医护通道", (w - service, 0, w, top), zone="back"),
        passage(g + ":rail", g + "后勤廊", (0, top, w, rail), zone="back"),
    ]
    desk = data.get("nursing") or data.get("triage")
    for pair, x, z in [([desk, data["therapy"]], 0, left), ([data["wc"], data["exam"]], front, w - service)]:
        if variant:
            pair = pair[::-1]
        _, parts = strip(pair, h, [z - x])
        if not parts:
            raise ValueError("Infeasible waiting frontage")
        a = y
        for s, (b, _) in zip(pair, parts):
            rooms.append(room(s, (x, a, z, a + b), hall["id"]))
            a += b
    for tasks, x, z in [(west, 0, d), (east, front, w - service)]:
        a = yb
        for s, (b, _) in tasks:
            rooms.append(room(s, (x, a, z, a + b), line))
            a += b
    rear = [r for r in items if r["sector"] == "rear"]
    rear = [
        next(s for s in rear if s["use"] == "supply"),
        *ordered([s for s in rear if s["use"] in {"office", "rest"}], "office"),
        *ordered([s for s in rear if s["use"] not in {"supply", "waste", "office", "rest"}], "clean"),
        next(s for s in rear if s["use"] == "waste"),
    ]
    # Use two coordinated depths for the clean office block and the smaller utility block.
    split = next(i for i, r in enumerate(rear) if r["use"] == "clean")
    split = max(2, min(split, len(rear) - 2))
    best = None
    for m in range(round(2.75 * split / STEP), round((w - 2.2 * (len(rear) - split)) / STEP) + 1):
        for t in [3.9, 4.5, 4.95]:
            a, first = strip(rear[:split], m * STEP, [t])
            if not first:
                continue
            for z in [3, 3.45, 3.9]:
                b, second = strip(rear[split:], w - m * STEP, [z])
                if not second:
                    continue
                score = a + b + 0.025 * (t - z) ** 2
                if best is None or score < best[0]:
                    best = score, first + second
    parts = best[1] if best else []
    if not parts:
        raise ValueError("Staff support frontage infeasible")
    x = 0
    for s, (b, t) in zip(rear, parts):
        rooms.append(room(s, (x, rail, x + b, rail + t), g + ":rail", True))
        x += b
    levels = [0, y, y + h, top, rail + min(t for b, t in parts)]
    if length > 10:
        levels.append(yb + sum(v[1][0] for v in east[: len(east) // 2]))
    return rooms, [(x, j) for j in levels for x in [0, front, w]]
