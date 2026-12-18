"""Allocate clinical bays, back-of-house rails and working rooms against reserved bearing lines."""

from collections import defaultdict
from itertools import product

from tools.layout10.partition import instances
from tools.layout12.compose import passage, placed


def inventory(case):
    by_group = defaultdict(lambda: defaultdict(list))
    specs = (s for s in case["schedule"] for _ in range(s["count"]))
    for r, s in zip(instances(case["schedule"]), specs, strict=True):
        by_group[r["group"]][r["kind"]].append(
            dict(r, mindim=s["mindim"], limits=[s["min_area"], s["max_area"]])
        )
    return by_group


def snap(x, step):
    return round(step * round(x / step) if step else x, 6)


def backing(g, frame, core, stitch):
    # Partition the back wall once. The control sizes each room independently at the same frontage.
    kinds = ["sterile_supply", "storage", "waste_handling"]
    if not core:
        kinds[1:1] = ["office", "staff_support"]
    widths = [5.55, 5.7, 4.95] if core else [3, 3.6, 3.9, 3, 2.7]
    if not g["storage"]:
        kinds.remove("storage")
        widths = [3.9, 4.2, 4.8, 3.3]
    w = frame["width"]
    bounds = [snap(sum(widths[:i]) * w / 16.2, frame["step"]) for i in range(len(widths) + 1)]
    tasks = [g[k][0] for k in kinds]
    targets = []
    low = []
    high = []
    for r, x, u in zip(tasks, bounds, bounds[1:]):
        d = u - x - 0.16
        targets.append(r["target"] / d + 0.16)
        low.append(max(r["mindim"] + 0.16, (r["limits"][0] + 0.06) / d + 0.16))
        high.append(r["limits"][1] / d + 0.16)
    step = frame["step"]
    ideals = [sum(targets) / len(tasks)] * len(tasks) if stitch else targets
    if stitch:
        low = [max(low)] * len(tasks)
        high = [min(high)] * len(tasks)
    depths = []
    for a, b, t in zip(low, high, ideals):
        d = snap(max(a, min(b, t)), step)
        if d < a:
            d += step or 1e-6
        if d > b:
            d -= step or 1e-6
        if d < a - 1e-5:
            raise ValueError("Incompatible rear span")
        depths.append(d)
    return [(r, x, u, d) for r, x, u, d in zip(tasks, bounds, bounds[1:], depths)]


def ward(g, frame, index, style, stitch):
    clinics = g["consultation"]
    count = len(clinics)
    if count not in (4, 5, 6, 7, 8) or len(g["treatment"]) != 1:
        raise ValueError("Unsupported clinical bank " + str(count))
    w, d, f, c = (frame[k] for k in ("width", "depth", "front", "consultation"))
    hall = g["hall"][0]
    k = f"u{index}"
    rail = k + "-work"
    core = style == "core" and count >= 6
    loop = style == "ring"
    rear = backing(g, frame, core, stitch)
    pairs, odd = divmod(count, 2)
    first = min(2, pairs) if style in ("middle", "ring") else 0
    # Reserve cross-spans BEFORE the subdivisions. Half a consultation pair can share a service bay.
    head = 6.75 + c if odd else 8.7
    end = head + c * pairs
    work = end + (3 if loop else c if core else 0)
    top = work + 2.7
    ys = [0]
    for height in [first * c, head, (pairs - first) * c]:
        while height > 9.15:
            part = 2 * c if height >= 3 * c - 0.001 else height / 2
            ys.append(ys[-1] + part)
            height -= part
        if height > 0.01:
            ys.append(ys[-1] + height)
    if core or loop:
        if ys[-1] - ys[-2] + work - end < 9.1:
            ys.pop()
        ys.append(work)
    ys.append(top + min(q[3] for q in rear))
    pins = list(product([0, f, w], ys)) if frame["step"] else []
    rooms = []

    def channel(key, title, rect, back=False):
        rooms.append(passage(key, title, rect, zone="back" if back else "public"))

    def office(r, rect, via, zone="clinical"):
        rooms.append(placed(r, rect, via=via, zone=zone))

    channel(k + "-side", "医护内廊", (f + d, 0, w, end), True)
    channel(rail, "医护工作廊", (0, work, w, top), True)
    if loop:
        channel(k + "-return", "诊区环廊", (0, end, w, work))
    if core:
        office(g["office"][0], (0, end, d, work), rail, "back")
        office(g["staff_support"][0], (f, end, f + d, work), rail, "back")
        channel(k + "-core", "工作前室", (d, end, f, work), True)
        channel(k + "-turn", "后场转接", (f + d, end, w, work), True)
    for r, x, u, height in rear:
        office(r, (x, top, u, top + height), rail, "back")
    for start, stop in [(0, first), (first, pairs)]:
        if start == stop:
            continue
        y = 0 if start == 0 and first else first * c + head
        key = k + f"-visit{start}"
        channel(key, "诊疗支廊", (d, y, f, y + c * (stop - start)))
        for i in range(start, stop):
            for j, x in enumerate([0, f]):
                office(clinics[2 * i + j], (x, y, x + d, y + c), key)
            y += c
    y0 = c * first
    rooms.append(placed(hall, (d, y0, f, y0 + head), axis=1, sign=1, zone="public"))
    if odd:
        left = [(g["triage"][0], 3.45), (g["toilet"][0], 3.3), (clinics[-1], c)]
        right = [(g["examination"][0], 5.4), (g["treatment"][0], head - 5.4)]
    else:
        left = [(g["triage"][0], 3.3), (g["treatment"][0], head - 3.3)]
        right = [(g["toilet"][0], 2.85), (g["examination"][0], head - 2.85)]
    for x, bank in [(0, left), (f, right)]:
        y = y0
        for room, height in bank:
            office(room, (x, y, x + d, y + height), hall["id"])
            y += height
    for row in rooms:
        row.update(unit=hall["id"], typology=style)
    return rooms, pins
