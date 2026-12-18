"""Place and reshape catchments on reachable passage fronts in the buildable domain."""

from math import dist, sqrt
from random import Random

import shapely as sh

from tools.layout10.location import domain
from tools.layout10.partition import corridor
from tools.layout_design import polygon

from .neighborhood import options, programs


def edges(b):
    x, y, u, v = b
    yield 0, v, x, u
    yield 1, u, y, v
    yield 2, y, x, u
    yield 3, x, y, v


def interfaces(b, rooms):
    for i, w, a, z in edges(b):
        for r in rooms:
            if r["kind"] == "corridor":
                _, wall, p, q = list(edges(r["box"]))[i]
                if abs(wall - w) < 1e-6:
                    yield i, w, a, z, p, q


def slide(rooms, a, b):
    for r in rooms:
        x, y, u, v = r["box"]
        yield r | {"box": [x + a, y + b, u + a, v + b]}


def ring(obj, ext, land):
    # Derive the inner face from the actual keep-out, not a removed occupied bay.
    x, y, u, v = polygon(obj).buffer(ext + 0.002, join_style="mitre").bounds
    w = 3.2
    b = (x - w, y - w, u + w, v + w)
    bars = [[x - w, y - w, u + w, y], [x - w, v, u + w, v + w], [x - w, y, x, v], [u, y, u + w, v]]
    if all(land.covers(sh.box(*r)) for r in bars):
        return b, [corridor(f"G{i}", r, "庭院回廊") for i, r in enumerate(bars)]


def trials(pools, project, land, rng, step, intent, ext):
    anchors = project["layout_site"]["entrance_anchors"]
    entry = anchors[0]["point"]
    service = anchors[-1]["point"]
    x, y, u, v = land.bounds
    center = land.centroid.coords[0]
    public = intent.get("public") or ("entry", "central", "distributed")[step % 3]
    focus = intent.get("focus")
    near = intent.get("near", [])
    span = sqrt(sum(z[0].width * z[0].depth for z in pools))
    mix = {"central": 0.13, "entry": 0.43, "distributed": 0.26}[public]
    target = tuple(a + (b - a) * mix for a, b in zip(center, entry))
    seed = None
    courts = [obj for obj in project.get("fixed_objects", []) if obj["kind"] == "court"]
    if courts and step % 4 != 3:
        seed = ring(rng.choice(courts), ext, land)
    data = []
    boxes = []
    centers = {}
    links = []
    order = list(range(len(pools)))
    rng.shuffle(order)
    if focus:
        order.sort(key=lambda i: pools[i][0].group != focus)
    elif step % 2:
        order.sort(key=lambda i: not any(r["kind"] == "registration" for r in pools[i][0].rooms))
    ports = []
    if seed:
        boxes.append(seed[0])
        data.extend(seed[1])
        ports.extend(interfaces(*seed))
    for idx in order:
        pool = pools[idx]
        grp = pool[0].group
        # Public frontage orients to a reachable joint; depth and bank count can change at each trial.
        subsets = rng.sample(pool[: min(20, len(pool))], min(5, len(pool)))
        choices = []
        if not ports:
            for trial in range(22):
                cx, cy = target if trial < 5 else (rng.uniform(x, u), rng.uniform(y, v))
                i = rng.randrange(4)
                b = rng.choice(subsets)
                w, h = (b.depth, b.width) if i % 2 else (b.width, b.depth)
                a = max(x + 0.01, min(cx - w / 2, u - w - 0.01))
                m = max(y + 0.01, min(cy - h / 2, v - h - 0.01))
                choices.append((b, i, (a, m, a + w, m + h), 0))
                if len(choices) == 1:
                    choices.extend((b, i2, (a, m, a + w, m + h), 0) for i2 in (i ^ 2,))
        else:
            for i, wall, low, high, lo, hi in ports:
                for b in subsets:
                    # Face-to-face or a perpendicular junction at the end of a foyer.
                    for side in (i, (i + 1) % 4, (i - 1) % 4):
                        wide, deep = (b.width, b.depth) if side == i else (b.depth, b.width)
                        reverse = side >= 2
                        if side == i:
                            starts = [low, high - wide, (hi + lo - wide) / 2]
                        else:
                            starts = [hi - wide, lo + 3.6 - wide] if reverse else [lo, hi - 3.6]
                        for a in starts:
                            if min(a + wide, hi) - max(a, lo) < 2.05:
                                continue
                            m = wall - deep if i >= 2 else wall
                            frame = (m, a, m + deep, a + wide) if i % 2 else (a, m, a + wide, m + deep)
                            choices.append((b, side, frame, min(a + wide, high) - max(a, low)))
        best = None
        for b, i, frame, touch in choices:
            a, m, c, d = frame
            if a < x or m < y or c > u or d > v:
                continue
            joined = 0
            penalty = 0
            for j, k, l, n in boxes:
                dx = min(l, c) - max(j, a)
                dy = min(n, d) - max(k, m)
                if min(dx, dy) > 1e-6:
                    break
                gap = -min(dx, dy)
                run = max(dx, dy)
                if run > 0 and gap < 1e-6:
                    joined += run
                if run > 0 and 1e-6 < gap < 8:
                    penalty += run * (8 - gap)
                    if gap < 1.5:
                        break
            else:
                mid = ((a + c) / 2, (m + d) / 2)
                front = [(mid[0], m), (a, mid[1]), (mid[0], d), (c, mid[1])][i]
                goal = target
                if grp == focus:
                    goal = {
                        "north": (center[0], v),
                        "south": (center[0], y),
                        "east": (u, center[1]),
                        "west": (x, center[1]),
                        "center": center,
                    }[intent.get("side", "center")]
                loss = dist(mid, goal) * (2.8 if grp == focus else 0.45)
                loss += dist(front, entry) * (0.53 if public == "entry" else 0.22) + 0.12 * dist(
                    mid, service
                )
                loss += sum(
                    1.8 * dist(mid, centers[g])
                    for pair in near
                    if grp in pair
                    for g in pair
                    if g in centers
                )
                if boxes:
                    loss += dist(front, target) * (0.62 if public == "central" else 0.18)
                    loss -= 0.46 * joined + 0.2 * touch
                if not ports:
                    # A distant independent staff approach needs a return path.
                    # Size support flanks before accepting the first seed.
                    work = [r for r in b.rooms if r["name"] == "工作通廊"]
                    back = any(r["name"] == "联络廊" for r in b.rooms)
                    remote = len(anchors) > 1 and dist(entry, service) > span
                    if remote:
                        if (
                            len(work) < 2
                            and len(subsets) > 1
                            and any(sum(r["name"] == "工作通廊" for r in z.rooms) > 1 for z in subsets)
                        ):
                            continue
                        loss += 12 * (not back) + 10 * (len(work) < 2)
                    elif len(anchors) == 1:
                        loss += 6 * max(0, len(work) - 1)
                loss += b.cost + penalty + rng.random() * span * 0.16
                if (not best or loss < best[0]) and land.covers(sh.box(*frame)):
                    best = loss, b, i, frame
        if not best:
            return
        _, b, i, frame = best
        a, m, c, d = frame
        rows = list(slide(b.orient(i, rng.choice([False, True])), a, m))
        centers[grp] = ((a + c) / 2, (m + d) / 2)
        links.append({"group": grp, "box": frame, "side": i, "alternatives": len(pool)})
        boxes.append(frame)
        data.extend(rows)
        ports.extend(interfaces(frame, rows))
    return data, {"steps": links, "court": bool(seed), "public": public}


def candidates(project, rooms, required, seed, inner, outer, intent):
    units = programs(rooms, required, project)
    pools = [options(p, i, seed, inner) for i, p in enumerate(units)]
    if not pools or not all(pools):
        return
    ext = outer - inner / 2
    land = domain(project).buffer(-ext - 1e-5, join_style="mitre")
    sh.prepare(land)
    rng = Random(seed)
    budget = 36 if len(pools) <= 4 else 18
    for step in range(budget):
        proposal = trials(pools, project, land, rng, step, intent, ext)
        if proposal:
            yield proposal
