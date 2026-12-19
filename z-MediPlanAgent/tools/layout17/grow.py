"""Beam search on free edges, persistent placement masks and unlabeled topology diversity."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from math import dist, log1p
from random import Random

from .parts import units
from .site import Field
from .tiles import attachments, seed_pose


@dataclass
class State:
    poses: list
    boxes: tuple
    free: int
    loss: float
    hops: int
    joins: float
    turns: int
    open_area: float
    branch: int
    score: float


def collision(boxes, prior):
    joins = 0.0
    for x, y, u, v in boxes:
        for a, b, c, d in prior:
            dx = min(c, u) - max(x, a)
            dy = min(d, v) - max(y, b)
            if dx > 0 and dy > 0:
                return None
            if min(dx, dy) == 0:
                joins += max(dx, dy)
            if -2.55 < min(dx, dy) < 0 and max(dx, dy) > 2.7:
                return None
    return joins


def extents(boxes):
    return tuple(f(v) for f, v in zip((min, min, max, max), zip(*boxes)))


def topology(poses, boxes):
    edges = defaultdict(list)
    for p in poses[1:]:
        edges[p.host].append(p)

    def branch(p):
        return (
            "("
            + ",".join(
                sorted(
                    str(int((q.axis - p.axis) % 2))
                    + ("s" if q.reach < 0 else "g" if q.garden else "a")
                    + branch(q)
                    for q in edges[p.key]
                )
            )
            + ")"
        )

    x, y, u, v = extents(boxes)
    return branch(poses[0]) + "/" + str(sorted([round((u - x) / 3), round((v - y) / 3)]))


def orders(graph, index):
    clinical = graph["clinical"]
    others = [k for k in graph["parts"] if k not in clinical]
    rng = Random(1423 + index)
    # Vary the load order independently of the movement/area trade-off.
    if index % 3 == 1:
        rng.shuffle(others)
        return others[:1] + clinical + others[1:]
    if index % 3 == 2:
        names = list(graph["parts"])
        rng.shuffle(names)
        return names
    return clinical + sorted(others, key=lambda k: (k not in ("west", "east"), k))


def spine(poses, pods):
    # Aggregate consecutive runs in the same physical strip, including both ends.
    spans = {}
    longest = 0.0
    for p in poses:
        if p.reach < 0:
            continue
        a = p.pt(-p.reach, -2.1)
        b = p.pt(pods[p.key].length, -2.1)
        axis = p.axis % 2
        key = (axis, a[1 - axis])
        low, high = sorted((a[axis], b[axis]))
        if key in spans:
            x, y = spans[key]
            if max(low, x) <= min(high, y) + 0.001:
                low, high = min(x, low), max(y, high)
        spans[key] = (low, high)
        longest = max(longest, high - low)
    return longest


def expand(state, key, pods, field, g, options, priority):
    turncost, walkcost, density, depthcost, reach, zigzag, garden, benefit = options
    unit = pods[key]
    seen = set()
    here = state.poses
    w = g["weights"]
    children = Counter(p.host for p in here)
    courts = sum(bool(p.garden) for p in here)
    for parent in here:
        if parent.reach < 0:
            continue
        for p in attachments(parent, pods[parent.key], unit, reach, garden):
            occupied = p.boxes(unit)
            if occupied in seen:
                continue
            seen.add(occupied)
            joins = collision(occupied, state.boxes)
            if joins is None:
                continue
            free = field.feasible(state.free, occupied)
            if not free:
                continue
            price = field.prices[(free & -free).bit_length() - 1]
            rects = state.boxes + occupied
            x, y, u, v = extents(rects)
            area = (u - x) * (v - y)
            turns = state.turns + ((parent.axis - p.axis) % 2)
            hops = state.hops + p.chain
            direct = p.reach < 0
            passage = state.open_area + (0 if direct else (unit.length + p.reach) * 4.2 + 7.2 * p.garden)
            total = state.loss + priority * (
                0.47 * p.distance + 0.53 * dist(p.pt(unit.length / 2, 0), here[0].pt(9, 0))
            )
            shared = state.joins + joins
            branch = state.branch + int(bool(children[parent.key]))
            score = (
                walkcost * w["proximity"] * total
                + 0.18 * price * w["edge"]
                + turncost * turns
                + w["concentration"] * density * (area * 0.009 - 0.25 * shared)
                + depthcost * hops
                + 0.092 * passage
                + zigzag * branch * w["branch"]
                + 0.36 * max(u - x, v - y)
            )
            score += max(0, spine(here + [p], pods) - 42) * (0.8 + walkcost)
            score -= benefit * w["garden"] * min(1.3, courts + bool(p.garden))
            # Keep open ground behind the ambulance and transfer doors.
            if (
                unit.kind in ("acute", "inpatient")
                and collision([p.rect(5, unit.depth, 11, unit.depth + 2.4)], state.boxes) is None
            ):
                continue
            yield State(here + [p], rects, free, total, hops, shared, turns, passage, branch, float(score))


def prune(states, size):
    # Reserve parallel strands for different numbers of junctions and for less compact alternatives.
    states.sort(key=lambda t: t.score)
    groups = Counter()
    selected = []
    reserve = []
    for t in states:
        key = (t.turns, t.branch, t.hops, round(t.open_area / 50))
        if groups[key] < max(2, size // 6):
            selected.append(t)
            groups[key] += 1
            if len(selected) >= size:
                break
        else:
            reserve.append(t)
    return selected + reserve[: size - len(selected)]


def search(c, g, budget=12, seed=0, pitch=8.4, beam=14):
    if c["compact"]:
        return []
    field = Field(c["project"])
    rng = Random(seed)
    plans = []
    seedunit, parts = units(c, g, pitch)
    pods = {"entry": seedunit, **parts}
    primary = field.main["point"]
    cost = [
        (dist(primary, k), i)
        for i, k in enumerate(
            [
                (primary[0], field.y),
                (field.x + field.span[0], primary[1]),
                (primary[0], field.y + field.span[1]),
                (field.x, primary[1]),
            ]
        )
    ]
    directions = [i for _, i in sorted(cost)]
    cache = {}
    for i in range(budget):
        # Sample continuous preferences. There are no named form classes or coordinate templates.
        j = seed + i
        options = (
            rng.uniform(-21, 12),
            rng.uniform(0.22, 1.08),
            rng.uniform(-0.12, 1.6),
            rng.uniform(-8, 8),
            i % 3 != 0,
            rng.uniform(-14, 20),
            rng.choice([8.4, 10.8, 12.6]) if i % 4 == 1 else 0.0,
            rng.uniform(55, 145),
        )
        turn = directions[0 if i % 4 < 2 else (i // 4 + i % 4 - 1) % 3 + 1]
        start = seed_pose(turn)
        mask = field.start(start.pt(7, -14), turn, primary)
        field.cache = cache.setdefault(turn, {})
        initial = start.boxes(seedunit)
        mask = field.feasible(mask, initial)
        if not mask:
            continue
        states = [State([start], initial, mask, 0, 0, 0, 0, 0, 0, 0)]
        order = orders(g, j)
        for key in order:
            zoning = g["parts"][key]
            weight = 0.46 + 0.15 * log1p(g["links"].get(zoning + "/Z14", 0)) + 0.54 * (key in g["clinical"])
            states = prune([t for s in states for t in expand(s, key, pods, field, g, options, weight)], beam)
            if not states:
                break
        for t in states:
            access = []
            for e in field.other:
                for p in t.poses:
                    if p.key in e.get("groups", []) or (e["role"], p.key) in (
                        ("emergency", "west"),
                        ("inpatient", "east"),
                    ):
                        access.append((p.pt(pods[p.key].length / 2, 0), e["point"]))
            place = field.translate(t.free, t.boxes, access)
            if not place:
                continue
            price, dx, dy = place
            # Normalized selection score is independent of the preference draw.
            x, y, u, v = extents(t.boxes)
            diverse = topology(t.poses, t.boxes)
            quality = (
                t.loss * 0.48
                + price * 0.6
                + t.open_area * 0.10
                + 0.006 * (u - x) * (v - y)
                - 0.19 * t.joins
                + 0.6 * max(u - x, v - y)
            )
            plans.append(
                {
                    "score": round(quality, 4),
                    "seed": j,
                    "order": order,
                    "signature": diverse,
                    "poses": [asdict(p) for p in t.poses],
                    "pitch": pitch,
                    "turn": turn,
                    "dx": dx,
                    "dy": dy,
                    "options": options,
                    "spine": spine(t.poses, pods),
                    "bounds": [x, y, u, v],
                    "turns": t.turns,
                    "branch": t.branch,
                    "passage": t.open_area,
                    "gardens": sum(bool(p.garden) for p in t.poses),
                    "moves": t.free.bit_count(),
                }
            )
    return sorted(plans, key=lambda t: t["score"])
