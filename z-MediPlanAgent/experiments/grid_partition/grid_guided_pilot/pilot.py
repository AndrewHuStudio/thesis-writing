"""Offline brief-only comparison. Run with -B from this directory."""

from pathlib import Path
import sys, json, random, math, hashlib
from collections import Counter, defaultdict
from itertools import product
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2])]
import partition as p
from joint import linked, refine
from check import evaluate
from dimensions import review
from revision import continuity

source = HERE.parents[2] / "workspace/acceptance/analyst-external-110-1227/locked.json"
raw = source.read_bytes()
digest = hashlib.sha256(raw).hexdigest()
assert digest == "7982ad9cdd421a77d86a7b6463a81f4b2b9c8c433b9aaff11cc61e9a1c84b201"
data = json.loads(raw)
b = data["brief"]
# Omit drawing-dependent polish preferences and retain all actual design tests.
design = {
    k: v
    for k, v in data["design"].items()
    if k not in ("directed", "return_face", "coordinate_detail", "movement")
}
del data, raw
aim, u = p.schedule(b)
reach = (design["clear_goal"] + design["post"]) / design["metres_per_unit"]
members = {k: v[:] for k, v in b["graph"].items()}
owner = {x: h for h, v in members.items() for x in [h] + v}
missing = sorted(set(aim) - owner.keys())
for a, z, m in b["links"]:
    if z not in owner and a in owner:
        owner[z] = owner[a]
        members[owner[z]].append(z)
assert set(owner) == set(aim)
internal = defaultdict(list)
cross = defaultdict(list)
adj = defaultdict(set)
for a, z, m in linked(b):
    h, t = owner[a], owner[z]
    if h == t:
        internal[h].append((a, z, m))
    else:
        cross[h, t].append((a, z, m))
        cross[t, h].append((z, a, m))
        adj[h].add(t)
        adj[t].add(h)
demand = {h: sum(aim[x] for x in [h] + v) for h, v in members.items()}
# Estimate the floor reserve from competing service frontages.
extra = {
    h: max(0, reach * sum(math.sqrt(aim[x]) for x in v) / 2 - aim[h]) for h, v in members.items()
}
for h in demand:
    demand[h] += extra[h] - sum(extra.values()) * aim[h] / sum(aim[k] for k in members)


def zones(seed, draws, guided, pitch):
    rng = random.Random(seed)
    if guided is None:
        # Original area + snap routine, projected to hub edges for this stage only.
        coarse = dict(
            b,
            graph=members,
            links=[(a, z, m) for a, z, m in b["links"] if a in members and z in members],
        )
        for i, (_, plate, group, grid) in enumerate(p.skeletons(coarse, rng, draws, Counter())):
            yield i, plate, grid, group
        return
    for i in range(draws):
        w = round(100 * math.exp(rng.uniform(-0.375, 0.375)), 5)
        plate = (0, 0, w, round(10000 / w, 5))
        grid = [
            [round(t * j / n, 5) for j in range(n + 1)]
            for t in plate[2:]
            for n in [max(2, round(t / (pitch * u * rng.uniform(0.85, 1.15))))]
        ]
        keys = list(members)
        rng.shuffle(keys)

        def divide(keys, r):
            if len(keys) == 1:
                return {keys[0]: r}
            m = rng.randrange(1, len(keys))
            a, c = keys[:m], keys[m:]
            j = rng.randrange(2)
            if guided:
                connected = [(s, t) for s, t in cross if s in keys and t in keys]
                if connected:
                    left, right = next(
                        (pair for pair in connected if pair[0] == keys[m]), connected[0]
                    )
                    component = {left}
                    for _ in keys:
                        component.update(t for s, t in connected if s in component and t != right)
                    a = [k for k in keys if k in component]
                    c = [k for k in keys if k not in component]
                    if not c:
                        a, c = keys[:m], keys[m:]

                    def pressure(j):
                        length = r[3 - j] - r[1 - j]
                        need = sum(
                            width(mode)
                            for s in a
                            for t in c
                            for _, _, mode in cross.get((s, t), [])
                        )
                        bays = [t for t in grid[1 - j] if r[1 - j] < t < r[3 - j]]
                        span = length - len(bays) * design["post"] / design["metres_per_unit"]
                        return need / max(0.01, span)

                    if pressure(j) > 1 and pressure(1 - j) < pressure(j):
                        j = 1 - j
            x = r[j] + (r[j + 2] - r[j]) * sum(demand[k] for k in a) / sum(demand[k] for k in keys)
            axis = min(grid[j], key=lambda t: abs(t - x))
            slack = min(x - r[j], r[j + 2] - x)
            if guided:
                # Axis intervals and half bays compete against the area split.
                # Keep capacity for the opening load cut by this separation.
                def cost(t):
                    left, right = p.split(r, j, t)
                    loss = ((t - x) / slack) ** 2
                    for side, group in [(left, a), (right, c)]:
                        length = side[j + 2] - side[j]
                        load = max(sum(math.sqrt(aim[v]) for v in members[k]) for k in group)
                        perimeter = 2 * (length + r[3 - j] - r[1 - j])
                        loss += max(0, load / perimeter - 1) ** 2
                    return loss + 0.025 * (min(abs(t - v) for v in grid[j]) / u) ** 2

                ticks = grid[j]
                xs = ticks + [(a + c) / 2 for a, c in zip(ticks, ticks[1:])]
                x = min([x] + [v for v in xs if r[j] < v < r[j + 2]], key=cost)
            elif abs(axis - x) < slack * 0.07:
                x = axis
            left, right = p.split(r, j, x)
            return divide(a, left) | divide(c, right)

        group = divide(keys, plate)
        if any(p.rim(group[k], plate, g) < 0.65 * u for k, g in b["entrance"].items()):
            continue
        if any(p.span(group[h], group[t]) < 0.55 * u for h, t in cross):
            continue
        yield i, plate, grid, group


def width(mode):
    return (design["public_clear"] if mode == "public" else design["room_clear"]) / design[
        "metres_per_unit"
    ] + 0.6


def loss(r, grid):
    x, y, X, Y = r
    return (
        sum(
            min(a - x, X - a, c - y, Y - c)
            for a in grid[0]
            if x < a < X
            for c in grid[1]
            if y < c < Y
        )
        / u
    )


def build(h, zones, plate, grid, prior, rng, tries, guided, fail):
    r = zones[h]
    peers = [
        (a, prior.get(z, [zones[t]]), width(m)) for t in sorted(adj[h]) for a, z, m in cross[h, t]
    ]
    outside = b["entrance"].get(h)
    v = members[h]
    candidates = []

    def valid(loc, free):
        open_parts = [free[-1]]
        for rect in reversed(free[:-1]):
            if p.shared(open_parts, [rect]) < reach * 0.6:
                return False
            open_parts.append(rect)

        def get(k):
            return loc.get(k, free)

        if outside and max(p.rim(a, plate, outside) for a in free) < 0.65 * u:
            return False
        for a, rr, w in peers:
            if p.shared(get(a), rr) <= 0:
                return False
        return all(p.shared(get(a), get(z)) > 0 for a, z, m in internal[h] if a in loc or z in loc)

    for _ in range(tries):
        todo = rng.sample(v, len(v))
        available = r
        turns = []
        loc = {}
        scale = (p.size(r) - max(aim[h], reach**2)) / sum(aim[k] for k in v)
        scale = min(scale, rng.uniform(0.91, 1.04))
        if scale <= 0:
            continue
        score = 0
        while todo:
            options = []
            for side in range(4):
                j = side % 2
                f = 1 - j
                length = available[f + 2] - available[f]
                depth = available[j + 2] - available[j]
                for end in [0, -1, 1, 2, -2]:
                    front = length - (reach if end else 0)
                    if front <= 0:
                        continue
                    load = 0
                    for n, k in enumerate(todo, 1):
                        load += aim[k] * scale
                        if abs(end) == 2:
                            front = min(length - reach, load / math.sqrt(load / n))
                            if guided:
                                origin = available[f if end < 0 else f + 2]
                                choices = [
                                    abs(t - origin)
                                    for t in grid[f]
                                    if 0 < abs(t - origin) <= length - reach
                                ]
                                if choices:
                                    pick = min(choices, key=lambda t: abs(t - front))
                                    if abs(pick - front) < front * 0.15:
                                        front = pick
                        d = load / front
                        if depth - d < reach * 0.7:
                            break
                        if d * d > 3 * aim[k] or d * d < aim[k] / 3:
                            continue
                        shape = max(abs(math.log(d * d / aim[x])) for x in todo[:n])
                        if shape > 1.2:
                            continue
                        if (
                            n < len(todo)
                            and p.size(available) - length * d
                            < sum(aim[t] for t in todo[n:]) * scale + reach**2 * 0.6
                        ):
                            continue
                        band, left = p.cut(available, side, d)
                        more = turns[:]
                        if end:
                            turn, band = p.cut(band, f if end > 0 else f + 2, length - front)
                            more.append(turn)
                        price = shape + rng.expovariate(2) + 0.35 * bool(end) - n / len(todo)
                        if guided:
                            price += loss(band, grid) / n
                        options.append((price, n, band, left, more, f, d))
            for price, n, band, left, more, f, d in sorted(options):
                new = loc.copy()
                for k in todo[: n - 1]:
                    part, band = p.cut(band, f, aim[k] * scale / d)
                    new[k] = [part]
                new[todo[n - 1]] = [band]
                if valid(new, more + [left]):
                    loc, turns, available = new, more, left
                    todo = todo[n:]
                    score += price
                    break
            else:
                break
        if todo:
            continue
        loc[h] = turns + [available]
        for a, rr, w in peers:
            score += max(0, w - p.shared(loc[a], rr))
        for a, z, m in internal[h]:
            score += max(0, width(m) - p.shared(loc[a], loc[z]))
        score += abs(sum(map(p.size, loc[h])) / aim[h] - 1)
        score += sum(loss(loc[k][0], grid) for k in v)
        candidates.append((score, loc))
    if not candidates:
        fail[h] += 1
    return min(candidates, key=lambda x: x[0], default=None)


def sample(seed, draws, tries, guided, pitch):
    fail = Counter()
    results = []
    start = perf_counter()
    for i, plate, grid, group in zones(seed, draws, guided, pitch):
        fail["coarse"] += 1
        rng = random.Random(seed + draws + i)
        prior = {}
        score = 0
        for h in sorted(members, key=lambda k: -len(members[k])):
            best = build(h, group, plate, grid, prior, rng, tries, guided, fail)
            if not best:
                break
            score += best[0]
            prior.update(best[1])
        else:
            results.append(
                dict(
                    score=score,
                    draw=i,
                    parts=prior,
                    zones=group,
                    grid=grid,
                    plate=plate,
                    study_dimensions=design,
                )
            )
    print(guided, pitch, fail, len(results), perf_counter() - start, flush=True)
    return sorted(results, key=lambda a: a["score"]), fail
