"""Controlled comparison: one graph partition tree per draw, two axis policies."""

import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent))
from pilot import (
    p,
    design,
    b,
    digest,
    members,
    demand,
    cross,
    u,
    width,
    build,
    refine,
    random,
    math,
    Counter,
    perf_counter,
    json,
    hashlib,
)
import ortools, shapely

SEED = 17
BLOCK = 16000
DRAWS = 2 * BLOCK
PITCH = 2.4
TRIES = 14
TOTAL = 12.6


def write(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False)


def draws():
    rng = random.Random(SEED)
    for i in range(DRAWS):
        w = round(100 * math.exp(rng.uniform(-0.375, 0.375)), 5)
        plate = (0, 0, w, round(10000 / w, 5))
        grid = [
            [round(t * j / n, 5) for j in range(n + 1)]
            for t in plate[2:]
            for n in [max(2, round(t / (PITCH * u * rng.uniform(0.85, 1.15))))]
        ]
        keys = list(members)
        rng.shuffle(keys)

        def tree(keys):
            if len(keys) == 1:
                return keys[0]
            m = rng.randrange(1, len(keys))
            j = rng.randrange(2)
            edges = [(s, t) for s, t in cross if s in keys and t in keys]
            a, c = keys[:m], keys[m:]
            if edges:
                left, right = next((e for e in edges if e[0] == keys[m]), edges[0])
                component = {left}
                for _ in keys:
                    component.update(t for s, t in edges if s in component and t != right)
                if len(component) < len(keys):
                    a = [k for k in keys if k in component]
                    c = [k for k in keys if k not in component]
            need = sum(width(mode) for s in a for t in c for _, _, mode in cross.get((s, t), []))
            fraction = sum(demand[k] for k in a) / sum(demand[k] for k in keys)
            return j, need, fraction, tree(a), tree(c)

        yield i, plate, grid, tree(keys)


def partition(tree, r, grid, use_axes):
    if isinstance(tree, str):
        return {tree: r}
    j, need, fraction, left, right = tree
    # Identical interface pressure and orientation rule in both arms.
    if r[3 - j] - r[1 - j] < need and r[j + 2] - r[j] > r[3 - j] - r[1 - j]:
        j = 1 - j
    x = r[j] + (r[j + 2] - r[j]) * fraction
    if use_axes:
        # Compete on allocation error and distance to an actual support line.
        slack = min(x - r[j], r[j + 2] - x)
        ticks = grid[j]
        xs = ticks + [(a + c) / 2 for a, c in zip(ticks, ticks[1:])]

        def price(t):
            return ((t - x) / slack) ** 2 + 0.025 * (min(abs(t - v) for v in ticks) / u) ** 2

        x = min([x] + [v for v in xs if r[j] < v < r[j + 2]], key=price)
    a, c = p.split(r, j, x)
    return partition(left, a, grid, use_axes) | partition(right, c, grid, use_axes)


def run(folder, use_axes):
    start = perf_counter()
    folder.mkdir()
    fail = Counter()
    bases = []
    fingerprint = hashlib.sha256()
    changed = []
    for i, plate, grid, tree in draws():
        fingerprint.update(repr((plate, grid, tree)).encode())
        zones = partition(tree, plate, grid, use_axes)
        if any(p.rim(zones[k], plate, g) < 0.65 * u for k, g in b["entrance"].items()):
            fail["entrance"] += 1
            continue
        if any(p.span(zones[h], zones[t]) < 0.55 * u for h, t in cross):
            fail["contact"] += 1
            continue
        fail["coarse"] += 1
        rng = random.Random(SEED + BLOCK + i)
        prior = {}
        for h in sorted(members, key=lambda k: -len(members[k])):
            # Same room generator, post loss and frontage policy in both arms.
            choice = build(h, zones, plate, grid, prior, rng, TRIES, True, fail)
            if not choice:
                break
            prior.update(choice[1])
        else:
            bases.append(
                dict(
                    draw=i,
                    parts=prior,
                    zones=zones,
                    grid=grid,
                    plate=plate,
                    study_dimensions=design,
                )
            )
    elapsed = perf_counter() - start
    print(folder.name, fail, len(bases), elapsed, flush=True)
    write(
        folder / "starts.json",
        dict(
            seed=SEED,
            draws=DRAWS,
            tries=TRIES,
            pitch=PITCH,
            total_budget=TOTAL,
            grid_cut=use_axes,
            seconds=elapsed,
            counts=fail,
            tree_digest=fingerprint.hexdigest(),
            source=digest,
            versions=[sys.version, ortools.__version__, shapely.__version__],
            bases=bases,
        ),
    )
    spent = 0
    for base in bases:
        t = perf_counter()
        plan = refine(b, base, TOTAL / len(bases), SEED)
        spent += plan["spent"]
        write(folder / (str(base["draw"]) + ".json"), dict(plan=plan, seconds=perf_counter() - t))
        print(folder.name, base["draw"], plan["status"], flush=True)
    write(folder / "elapsed.json", dict(spent=spent, seconds=perf_counter() - start))


if __name__ == "__main__":
    root = OUT / sys.argv[1]
    root.mkdir()
    for flag in (False, True):
        run(root / ("axis" if flag else "area"), flag)
