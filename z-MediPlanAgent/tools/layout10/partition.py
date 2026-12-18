"""Fit a continuous common building depth to departmental banks, preserving net targets."""

from collections import defaultdict
from itertools import chain
from math import sqrt
from random import Random

from .doors import COUNTERS, STAFF
from .organization import distribute


def instances(schedule):
    rooms = []
    for i, r in enumerate(schedule, 1):
        if r["count"] <= 0 or r["area"] <= 0 or r["kind"] == "corridor":
            raise ValueError("Expected positive program, excluding generated circulation")
        for j in range(1, r["count"] + 1):
            key = f"brief:{r['key']}:{j}" if "key" in r else f"R{i:03}-{j:02}"
            rooms.append(
                {
                    "id": key,
                    "group": r["group"],
                    "name": r["name"],
                    "kind": r["kind"],
                    "target": r["area"],
                    "minimum_seats": r.get("minimum_seats", 0),
                }
            )
    if len({r["id"] for r in rooms}) != len(rooms):
        raise ValueError("Non-unique room identity")
    return rooms


def bundles(rooms, required):
    """Keep mandatory neighbours in a common run, even across service labels."""
    blocks = [[r] for r in rooms]
    for a, b in required:
        candidates = []
        for i, u in enumerate(blocks):
            for j, v in enumerate(blocks):
                if i == j or a not in (u[0]["name"], u[-1]["name"]) or b not in (v[0]["name"], v[-1]["name"]):
                    continue
                left = u if u[-1]["name"] == a else u[::-1]
                right = v if v[0]["name"] == b else v[::-1]
                candidates.append(
                    (left[-1]["group"] != right[0]["group"], len(u) + len(v), i, j, left + right)
                )
        if candidates:
            _, _, i, j, block = min(candidates)
            blocks[i] = block
            blocks.pop(j)
    return blocks


def area(unit):
    return sum(r["target"] for r in unit)


def priority(unit):
    return min(
        0 if r["kind"] in COUNTERS else 1 if r["kind"] == "hall" else 3 if r["kind"] in STAFF else 2
        for r in unit
    )


def group_banks(blocks, lanes, rng):
    """Reserve a service radius around each hall before balancing bank loading."""
    groups = defaultdict(list)
    for unit in blocks:
        groups[unit[0]["group"]].append(unit)
    order = list(groups)
    rng.shuffle(order)
    order.sort(key=lambda g: min(map(priority, groups[g])))
    target = sum(map(area, blocks)) / lanes
    clusters = [[] for _ in range(lanes)]
    load = [0] * lanes
    for g in order:
        members = groups[g][:]
        rng.shuffle(members)
        size = sum(map(area, members))
        count = min(lanes, max(1, round(size / target)))
        choices = sorted(range(lanes), key=load.__getitem__)[:count]
        for unit in sorted(members, key=area, reverse=True):
            k = min(choices, key=load.__getitem__)
            if load[k] + area(unit) > 1.36 * target and min(load) < 0.65 * target:
                k = load.index(min(load))
            clusters[k].append(unit)
            load[k] += area(unit)
    # Redistribute whole pairs/rooms only if a strip would be starved of frontage.
    for _ in blocks:
        i, j = load.index(max(load)), load.index(min(load))
        if i == j or (load[i] < 1.16 * target and load[j] > 0.85 * target):
            break
        gap = load[i] - load[j]
        unit = min(clusters[i], key=lambda u: abs(area(u) - gap * 0.5) + 10 * (priority(u) < 2))
        if area(unit) >= gap:
            break
        clusters[i].remove(unit)
        clusters[j].append(unit)
        load[i] -= area(unit)
        load[j] += area(unit)
    return clusters


def arrange(cluster, rng):
    """Separate the two banks by size and aim for congruent spans across the passage."""
    banks = [[], []]
    load = [0.0, 0.0]
    rng.shuffle(cluster)
    for unit in sorted(cluster, key=area, reverse=True):
        k = int(load[0] > load[1])
        banks[k].append(unit)
        load[k] += area(unit)
    if not all(banks):
        return None
    for bank in banks:
        bank.sort(key=lambda v: (priority(v), -area(v)))
    return banks


def column_width(rows, height, traffic, t, hall=None):
    """Strictly decreasing sum of A/(W-nt) fixes W without rounding per room."""
    free = height - len(rows) * (traffic / 2 + t)
    if free <= 0:
        raise ValueError("Negative net depth")
    sizes = [(sum(map(area, v)), t * sum(map(len, v))) for v in rows]
    if hall:
        sizes.append((hall["target"], t))
        free += traffic - t
    low = max(n for _, n in sizes)
    high = low + sum(a for a, _ in sizes) / free
    for _ in range(42):
        mid = (low + high) * 0.5
        if sum(a / (mid - n) for a, n in sizes) > free:
            low = mid
        else:
            high = mid
    return high, [a / (high - n) for a, n in sizes]


def align(bank, depth, t, prior, from_left, rng):
    """Move whole width runs, never round a partition independently of its neighbours."""
    best = None
    for i in range(min(26, 3 * len(bank) + 1)):
        order = bank[:]
        if i:
            rng.shuffle(order)
        if not from_left:
            order.reverse()
        row = list(chain.from_iterable(order))
        offsets = []
        cursor = 0.0
        cost = 0.0
        for r in row:
            if cursor:
                distance = min((abs(p - cursor) for p in prior), default=10)
                if distance < 1e-5:
                    cost -= 3
                elif distance < 0.42:
                    cost += 2
                offsets.append(cursor)
            cursor += t + r["target"] / depth
        for j, r in enumerate(row):
            if r["kind"] in COUNTERS | {"hall"}:
                cost += 0.56 * (j if from_left else len(row) - 1 - j)
        if best is None or cost < best[0]:
            best = (cost, row, offsets)
    return best


def corridor(key, bounds, name):
    return {"id": key, "group": "交通", "name": name, "kind": "corridor", "box": bounds, "target": None}


def compose(clusters, cols, levels, height, traffic, street, t, rng, court=None, cut=None):
    """Join several short two-sided passages with full-height interdepartmental streets."""
    chosen = [[] for _ in range(cols)]
    centers = sorted(range(cols), key=lambda c: abs(c - (cols - 1) / 2))
    if court:
        centers.remove(0)
        centers.append(0)

    def representative(cluster):
        sizes = defaultdict(float)
        for unit in cluster:
            sizes[unit[0]["group"]] += area(unit)
        return max(sizes, key=sizes.get)

    waiting = {representative(c) for c in clusters if min(map(priority, c)) == 0}

    def order(c):
        g = representative(c)
        return (g not in waiting, g, min(map(priority, c)))

    slots = [
        c
        for c in centers
        for _ in range(levels - int(bool(court) and c == 0) - int(bool(cut) and c == cut[0]))
    ]
    placed = distribute(sorted(clusters, key=order), cols, levels, slots, bool(court), rng)
    for col, cluster in zip(slots, placed, strict=True):
        pair = arrange(cluster, rng)
        if not pair:
            return
        chosen[col][:0] = pair
    if court:
        _, members = court
        chosen[0][:0] = arrange([[r] for r in members], rng)
    rooms = []
    x = 0.0
    penalty = 0.0
    recess = None
    for col, rows in enumerate(chosen):
        waiting = court[0] if col == 0 and court else None
        gap = cut[1] if cut and col == cut[0] else 0
        width, depths = column_width(rows, height - gap, traffic, t, waiting)
        last = []
        y = 0.0
        for j, (bank, depth) in enumerate(zip(rows, depths)):
            if gap and j == cut[2]:
                recess = [x, y, x + width, y + gap]
                y += gap
                last = []
            if depth < 2.6 or depth > 7.8:
                return
            cost, row, last = align(bank, depth, t, last, col >= cols / 2, rng)
            penalty += cost
            if waiting and j == 1:
                span = depths[-1] + t
                rooms.append(waiting | {"box": [x, y, x + width, y + span], "through": True})
                y += span
            elif j % 2:
                rooms.append(corridor(f"C{col}-{j // 2}", [x, y, x + width, y + traffic], "诊区通廊"))
                y += traffic
            u = x
            for r in row:
                opening = r["target"] / depth
                if opening < 1.95 or (r["kind"] in COUNTERS and opening < 2.8):
                    return
                if r["kind"] == "consultation" and min(opening, depth) < 2.8:
                    return
                penalty += max(0, 3.1 - opening) ** 2 * 7 + max(0, depth - 5.4) ** 2
                rooms.append(r | {"box": [u, y, u + opening + t, y + depth + t]})
                u += opening + t
            y += depth + t
            if abs(u - x - width) > 1e-6:
                raise ArithmeticError("Bank did not close")
        if abs(height - y) > 1e-6:
            raise ArithmeticError("Column did not close")
        x += width
        if col + 1 < cols:
            rooms.append(corridor(f"M{col}", [x, 0, x + street, height], "医院街"))
            x += street
    return {
        "rooms": rooms,
        "width": x,
        "height": height,
        "cols": cols,
        "levels": levels,
        "penalty": penalty,
        "recess": recess,
    }


def catchment(rooms, project):
    requested = project.get("joint_program", {}).get("mandatory_halls", [])
    if not requested:
        return rooms, None
    if len(requested) > 1:
        raise ValueError("Only one mandatory waiting cut supported")
    key = requested[0]
    hall = next((r for r in rooms if r["id"] == key), None)
    unit = next((u for u in project.get("waiting_units", []) if u["hall"] == key), None)
    if not hall or not unit:
        raise ValueError("Missing mandatory waiting assignment")
    members = [
        r
        for r in rooms
        if r["kind"] == "consultation"
        and r["id"].startswith("brief:")
        and r["id"].split(":")[1] in unit["serves"]
    ]
    if len(members) < 2:
        raise ValueError("Need both sides of the mandatory hall")
    return [r for r in rooms if r != hall and r not in members], (hall, [r | {"via": key} for r in members])


def frames(rooms, required, strategy, seed, inner, project):
    rng = Random(seed)
    regular, court = catchment(rooms, project)
    blocks = bundles(regular, required)
    n = len(rooms)
    target = sqrt(sum(r["target"] for r in rooms) * 1.42)
    choices = []
    from tools.layout_design import polygon

    fixed = project.get("fixed_objects", [])
    land = polygon(project["layout_site"]["buildable_areas"][0])
    stepped = land.area < land.envelope.area * 0.93
    for levels in range(1, max(3, round(target / 9) + 2)):
        for cols in range(2, min(8, n // 4 + 1)):
            density = n / (levels * cols)
            if 3.4 <= density <= 15 or (n < 10 and levels == 1 and cols == 2):
                score = abs(target - 11.85 * levels) / target + abs(density - 9) / 12
                choices.append((score, cols, levels))
    for _, cols, levels in sorted(choices)[:13]:
        for step in range(5):
            traffic = 2.8 if strategy != "flow" else 3.0
            street = 3.8 if strategy != "compact" else 3.5
            depth = [4.45, 4.1, 4.65, 3.85, 4.28][step]
            h = (2 * (depth + inner) + traffic) * levels
            clusters = group_banks(blocks, cols * levels - int(bool(court)), rng)
            if any(len(c) < 2 for c in clusters):
                continue
            trial = compose(clusters, cols, levels, h, traffic, street, inner, rng, court)
            if trial:
                yield trial
            if levels < 3 or cols < 3 or not (fixed or stepped or strategy == "daylight"):
                continue
            # A complete bay is removed and the full programme is redistributed.
            # A middle cut needs a transverse link both above and below it.
            edge = stepped and (step % 2 or not fixed and strategy != "daylight")
            if edge:
                cut = (cols - 1, h / levels, 0)
            else:
                index = 1 + step % (cols - 2)
                cut = (index, h / levels, 2 * max(1, (levels - 1) // 2))
            reduced = group_banks(blocks, cols * levels - int(bool(court)) - 1, rng)
            if min(map(len, reduced)) >= 2:
                trial = compose(reduced, cols, levels, h, traffic, street, inner, rng, court, cut)
                if trial:
                    yield trial
