"""Experimental continuous partition on a movable reference grid, in area-share units."""

import math
import random

from collections import defaultdict, Counter

from shapely import box, union_all


def size(r):
    return (r[2] - r[0]) * (r[3] - r[1])


def split(r, j, x):
    a, b = list(r), list(r)
    a[2 + j] = b[j] = round(x, 5)
    return tuple(a), tuple(b)


def cut(r, side, delta):
    j = side % 2
    a, b = split(r, j, r[side] + delta * (1 if side < 2 else -1))
    return (a, b) if side < 2 else (b, a)


def span(a, b):
    for j in (0, 1):
        if a[j] == b[j + 2] or a[j + 2] == b[j]:
            return max(0, min(a[3 - j], b[3 - j]) - max(a[1 - j], b[1 - j]))
    return 0


def rim(r, plate, gate):
    return max(
        [0]
        + [
            r[3 - i % 2] - r[1 - i % 2]
            for i in range(4)
            if r[i] == plate[i] and (gate == "exterior" or (i == 1 and gate == "south"))
        ]
    )


def schedule(brief):
    targets = {k: 10000 * r["share"] for k, r in brief["rooms"].items()}
    # Derive an abstract module from the brief, not from a reference plan or scale.
    areas = sorted(targets[k] for k in brief["interfaces"])
    unit = math.sqrt(areas[len(areas) // 2])
    return targets, unit


def skeletons(brief, rng, attempts, counts):
    targets, u = schedule(brief)
    graph = brief["graph"]
    demand = {h: targets[h] + sum(targets[k] for k in members) for h, members in graph.items()}
    area = sum(demand.values())
    # Grid hypotheses bound the working plate, not the number of rooms per bay.
    pitch = 2 * u
    for turn in range(attempts):
        ratio = math.exp(rng.uniform(-0.75, 0.75))
        w = round(math.sqrt(area * ratio), 5)
        h = round(area / w, 5)
        plate = (0, 0, w, h)
        grid = [
            [round(t * i / n, 5) for i in range(n + 1)]
            for t in (w, h)
            for n in [max(2, round(t / (pitch * rng.uniform(0.85, 1.15))))]
        ]
        zones = {}

        def divide(keys, r):
            if len(keys) == 1:
                zones[keys[0]] = r
                return
            t = rng.randrange(1, len(keys))
            a, b = keys[:t], keys[t:]
            j = rng.randrange(2)
            fraction = sum(demand[k] for k in a) / sum(demand[k] for k in keys)
            x = r[j] + fraction * (r[j + 2] - r[j])
            axis = min(grid[j], key=lambda tick: abs(tick - x))
            slack = min(x - r[j], r[j + 2] - x)
            if abs(axis - x) < slack * 0.07:
                x = axis
            a0, b0 = split(r, j, x)
            divide(a, a0)
            divide(b, b0)

        keys = list(graph)
        rng.shuffle(keys)
        divide(keys, plate)
        if any(rim(zones[k], plate, gate) < 0.65 * u for k, gate in brief["entrance"].items()):
            continue
        if any(span(zones[a], zones[b]) < 0.55 * u for a, b, _ in brief["links"]):
            continue
        counts["coarse_contacts"] += 1
        penalty = 0
        for k, r in zones.items():
            w, h = r[2] - r[0], r[3] - r[1]
            # Price frontage from the actual member loads rather than a count cap.
            access = sum(math.sqrt(targets[x]) for x in graph[k])
            penalty += max(0, access / (2 * (w + h)) - 1) ** 2
            penalty += max(0, math.sqrt(max(targets[x] for x in graph[k])) / min(w, h) - 1) ** 2
        yield penalty, plate, zones, grid


def parts(r, rooms, aim, rng, step, peers, plate, outside):
    """Carve variable portions of any exposed edge; leave the remaining circulation connected."""
    available = r
    boxes = {}
    hub = []
    todo = list(rooms)
    rng.shuffle(todo)
    surplus = size(r) - sum(aim[k] for k in todo)
    while todo:
        proposals = []

        for side in range(4):
            j = side % 2
            f = 1 - j
            length = available[f + 2] - available[f]
            depth = available[j + 2] - available[j]
            # Try both full cuts and setbacks paid for by the same shared-space budget.
            for end in (0, 1, -1):
                margin = 0 if not end else step * rng.uniform(0.85, 1.4)
                front = length - margin
                if front <= 0:
                    continue
                load = 0
                for i, k in enumerate(todo, 1):
                    load += aim[k]
                    d = load / front
                    if d >= depth:
                        break
                    if margin * d > surplus * 0.85:
                        break
                    left = depth - d
                    if i == len(todo) and min(left, length) < 0.75 * step:
                        continue
                    if max(d * d / aim[k], aim[k] / d**2) > 3:
                        continue
                    small = min(aim[z] for z in todo[:i])
                    large = max(aim[z] for z in todo[:i])
                    cost = max(d * d / small, large / d**2)
                    if i < len(todo):
                        short = math.sqrt(min(aim[z] for z in todo[i:]))
                        cost += max(0, short / min(left, length) - 1) ** 2
                    cost -= 0.75 * i / len(todo)
                    proposals.append((cost + rng.expovariate(1.65), i, side, d, margin, end))
        if not proposals:
            return None
        for _, n, side, d, margin, end in sorted(proposals):
            band, next_r = cut(available, side, d)
            f = 1 - side % 2
            turns = hub.copy()
            if margin:
                turnout, band = cut(band, f if end > 0 else f + 2, margin)
                turns.append(turnout)
            free = turns + [next_r]
            if any(shared(free, [v]) < 0.86 * step for v in peers):
                continue
            if outside and max(rim(z, plate, outside) for z in free) < 1.81 * step:
                continue
            if any(shared(free, [v]) < 0.56 * step for v in boxes.values()):
                continue
            if turns and any(shared([t], [v for v in free if v is not t]) < 0.72 * step for t in turns):
                continue
            if any(max(d * d / aim[k], aim[k] / d**2) > 2.65 for k in todo[:n]):
                continue
            if margin:
                surplus -= size(turnout)
            for k in todo[: n - 1]:
                boxes[k], band = cut(band, f, aim[k] / d)
            boxes[todo[n - 1]] = band
            todo = todo[n:]
            hub, available = turns, next_r
            break
        else:
            return None
    return boxes, hub + [available]


def shared(pieces, other):
    return max((span(a, b) for a in pieces for b in other), default=0)


def options(brief, key, r, peers, plate, grid, rng, tries):
    goal, u = schedule(brief)
    # Prototype dimensionless reach and opening clearances are not code minima.
    step = u * 0.36
    members = brief["graph"][key]
    for i in range(tries):
        # Let circulation compete for regional capacity instead of fixing a width.
        ratio = size(r) / sum(goal[k] for k in members + [key])
        factor = ratio * rng.uniform(0.91, 1.04)
        adjust = min(factor, (size(r) - goal[key] * 0.87) / sum(goal[k] for k in members))
        aim = {k: goal[k] * adjust for k in members}
        if min(aim.values()) <= 0:
            continue
        allocation = parts(r, members, aim, rng, step, peers, plate, brief["entrance"].get(key))
        if not allocation:
            continue
        boxes, hub = allocation
        if min(min(z[2] - z[0], z[3] - z[1]) for z in hub) < step * 0.7:
            continue
        if any(
            shared(hub, [v]) < (u * 0.45 if brief["interfaces"][k] == "counter" else u * 0.20)
            for k, v in boxes.items()
        ):
            continue
        if (
            key in brief["entrance"]
            and max(rim(z, plate, brief["entrance"][key]) for z in hub) < u * 0.65
        ):
            continue
        if any(shared(hub, [p]) < u * 0.31 for p in peers):
            continue
        if any(
            max(v[2] - v[0], v[3] - v[1]) > 2.65 * min(v[2] - v[0], v[3] - v[1]) for v in boxes.values()
        ):
            continue
        shape = union_all([box(*z) for z in hub])
        if (
            shape.geom_type != "Polygon"
            or shape.buffer(-step * 0.30, join_style="mitre").geom_type != "Polygon"
        ):
            continue
        penalty = abs(shape.area - goal[key]) / goal[key] + len(hub) * 0.025
        for k, v in boxes.items():
            a, b = v[2] - v[0], v[3] - v[1]
            penalty += abs(size(v) - goal[k]) / size(r) * 5
            penalty += math.log(a / b) ** 2 / len(boxes)
            # Prefer partitions intercepting supports, measured against this grid hypothesis.
            for x in grid[0]:
                for y in grid[1]:
                    if v[0] < x < v[2] and v[1] < y < v[3]:
                        penalty += 0.24 * min(x - v[0], v[2] - x, y - v[1], v[3] - y) / u
        yield penalty, {key: hub, **{k: [r] for k, r in boxes.items()}}


def generate(brief, seed, attempts, tries):
    rng = random.Random(seed)
    counts = Counter(attempts=attempts)
    _, u = schedule(brief)
    graph = brief["graph"]
    adj = defaultdict(list)
    for a, b, _ in brief["links"]:
        adj[a].append(b)
        adj[b].append(a)
    for cost, plate, zones, grid in skeletons(brief, rng, attempts, counts):
        counts["trial"] += 1
        available = {}
        for k in sorted(zones, key=lambda k: len(graph[k]), reverse=True):
            others = [zones[j] for j in adj[k]]
            pool = list(options(brief, k, zones[k], others, plate, grid, rng, tries))
            if not pool:
                counts["blocked_" + k] += 1
                break
            available[k] = pool
        else:
            counts["pools"] += 1
            # Tree message passing for the authored service network.
            memo = {}

            def visit(k, prev):
                if k in memo:
                    return memo[k]
                candidates = []
                for score, loc in available[k]:
                    combined = dict(loc)
                    for j in adj[k]:
                        if j == prev:
                            continue
                        compatible = (
                            (w, plan) for w, plan in visit(j, k) if shared(loc[k], plan[j]) >= 0.30 * u
                        )
                        option = min(compatible, key=lambda x: x[0], default=None)
                        if not option:
                            break
                        score += option[0]
                        combined.update(option[1])
                    else:
                        candidates.append((score, combined))
                memo[k] = candidates
                return candidates

            best = min(visit(next(iter(graph)), None), key=lambda x: x[0], default=None)
            if best:
                counts["complete"] += 1
                yield dict(plate=plate, grid=grid, zones=zones, parts=best[1], cost=cost + best[0])
    print(dict(counts), flush=True)


def offset_shells(brief, base):
    """Slide either side of a continuous cut along the grid before joint search.

    Two exterior rectangles specify the open site. No interior residual can be
    absorbed into either exterior area. Use only cuts preserving all interfaces.
    """
    from copy import deepcopy

    _, u = schedule(brief)
    zones = base["zones"]
    for j in (0, 1):
        f = 1 - j
        pitch = base["grid"][f][1]
        for boundary in sorted({v[j] for v in zones.values()} - {0}):
            if any(z[j] < boundary < z[j + 2] for z in zones.values()):
                continue
            for direction in (True, False):
                trial = deepcopy(base)

                def move(r):
                    r = list(r)
                    for t in (f, f + 2):
                        r[t] = round(r[t] + pitch, 5)
                    return r

                for k, z in zones.items():
                    if (z[j] >= boundary) == direction:
                        trial["zones"][k] = move(z)
                        for ident in [k] + brief["graph"][k]:
                            trial["parts"][ident] = [move(r) for r in base["parts"][ident]]
                pieces = trial["parts"]
                if any(shared(pieces[a], pieces[b]) < 0.30 * u for a, b, _ in brief["links"]):
                    continue
                envelope = list(base["plate"])
                envelope[2 + f] = round(envelope[2 + f] + pitch, 5)
                trial["plate"] = envelope
                trial["grid"][f] = list(base["grid"][f]) + [envelope[2 + f]]
                if any(
                    max(rim(r, envelope, face) for r in pieces[k]) < 0.65 * u
                    for k, face in brief["entrance"].items()
                ):
                    continue
                halves = split(envelope, j, boundary)
                trial["exterior"] = [
                    cut(halves[int(direction)], f, pitch)[0],
                    cut(halves[int(not direction)], f + 2, pitch)[0],
                ]
                yield trial
