"""Bounded prefix-band placement using pilot primitives and input links."""

from diagnostic import *
from functools import lru_cache


@lru_cache(None)
def leaves(t):
    if isinstance(t, str):
        return (t,)
    return leaves(t[3]) + leaves(t[4])


def alternatives(tree, h):
    if isinstance(tree, str):
        return
    j, need, f, a, c = tree
    left = h in leaves(a)
    for v in alternatives(a if left else c, h):
        yield (j, need, f, v if left else a, c if left else v)
    yield (1 - j, need, f, a, c)
    # Redistribute a fraction of the smaller side within the area tolerance.
    shift = min(f, 1 - f) * design["goal"] / 1000
    for sign in (1, -1):
        yield (j, need, f + sign * shift, a, c)


def pressure(zones):
    risk = 0
    for k, v in members.items():
        r = zones[k]
        short, long = sorted(r[j + 2] - r[j] for j in range(2))
        depth = max(math.sqrt(aim[x] / 2.7) for x in v)
        risk += max(0, (depth + reach) / short - 1) ** 2
        risk += max(0, sum(math.sqrt(aim[x] / 2.7) for x in v) / (2 * (short + long)) - 1) ** 2
    for (a, c), links in cross.items():
        risk += (
            max(0, sum(width(m) for _, _, m in links) / max(0.1, p.span(zones[a], zones[c])) - 1)
            ** 2
        )
    return risk


def candidates(h, zones, plate, grid, prior, stats, remaining):
    r = zones[h]
    peers = [
        (a, prior.get(z, [zones[t]]), width(m)) for t in sorted(adj[h]) for a, z, m in cross[h, t]
    ]
    links = [(a, z, width(m)) for a, z, m in internal[h]]
    gate = b["entrance"].get(h)
    v = members[h]

    # Rooms with few eligible contact faces take precedence. Keep linked rooms adjacent in order.
    def priority(k):
        constraints = [rr for a, rr, w in peers if a == k]
        count = sum(sum(p.span(r, q) > 0 for q in rr) for rr in constraints)
        connected = sum(k in (a, z) and h not in (a, z) for a, z, w in links)
        return (count if constraints else math.inf, -connected, -aim[k])

    order = sorted(v, key=priority)
    if all(priority(k)[:2] == (math.inf, 0) for k in v):
        order = order[::2] + order[1::2][::-1]
    reserve = max(aim[h], reach * max(r[j + 2] - r[j] for j in range(2)))
    scale = max(0.91, min(1, (p.size(r) - reserve) / sum(aim[x] for x in v)))
    if scale <= 0:
        stats["area"] += 1
        return

    def viable(loc, free, left, todo):
        if gate and max(p.rim(q, plate, gate) for q in free) < 0.65 * u:
            return "rim", 0
        for i, q in enumerate(free[:-1]):
            if p.shared([q], free[i + 1 :]) < reach * 0.6:
                return "disconnect", 0
        penalty = 0
        for a, rr, w in peers:
            span = p.shared(loc.get(a, free if a == h else [left]), rr)
            if span < 0.1:
                return "peer", 0
            penalty += max(0, w - span) / w
        for a, z, w in links:
            if a not in loc and z not in loc:
                continue
            span = p.shared(
                loc.get(a, free if a == h else [left]), loc.get(z, free if z == h else [left])
            )
            if span < 0.1:
                return "internal", 0
            penalty += max(0, w - span) / w
        if todo:
            short = min(left[j + 2] - left[j] for j in (0, 1))
            if short < max(math.sqrt(aim[k] * scale / 3) for k in todo):
                return "shallow", 0
        return None, penalty

    def expand(todo, space, loc, turns):
        remaining[h] -= 1
        stats["expanded"] += 1
        options = []
        for side in range(4):
            j = side % 2
            f = 1 - j
            length = space[f + 2] - space[f]
            depth = space[j + 2] - space[j]
            load = 0
            for n, k in enumerate(todo, 1):
                load += aim[k] * scale
                if load > length * (depth - 0.7 * reach):
                    stats["depth"] += 1
                    break
                # Partial bands can leave an accessible turn at either end.
                fronts = [(length, 0)]
                if length > reach:
                    for t in sorted({length - reach, min(length - reach, math.sqrt(n * load))}):
                        fronts.extend([(t, f), (t, f + 2)])
                for front, end in fronts:
                    d = load / front
                    if depth - d < 0.7 * reach or not 1 / 3 <= d * d / (aim[k] * scale) <= 3:
                        continue
                    if (
                        n < len(todo)
                        and p.size(space) - length * d
                        < sum(aim[x] * scale for x in todo[n:]) + 0.6 * reach**2
                    ):
                        continue
                    shape = max(abs(math.log(d * d / (aim[x] * scale))) for x in todo[:n])
                    if shape > 1.2:
                        continue
                    band, left = p.cut(space, side, d)
                    more = turns
                    if front < length:
                        turn, band = p.cut(band, end, length - front)
                        more = turns + [turn]
                    for seq in [todo[:n]] if n == 1 else [todo[:n], todo[:n][::-1]]:
                        new = loc.copy()
                        tail = band
                        for x in seq[:-1]:
                            piece, tail = p.cut(tail, f, aim[x] * scale / d)
                            new[x] = [piece]
                        new[seq[-1]] = [tail]
                        free = more + [left]
                        reason, cost = viable(new, free, left, todo[n:])
                        if reason:
                            stats[reason] += 1
                            continue
                        cost += shape + sum(loss(new[x][0], grid) for x in seq) / n
                        cost += 0.35 * (front < length) - 2 * n / len(todo)
                        if n == len(todo):
                            cost -= 2
                        if n < len(todo):
                            rest = sum(aim[x] * scale for x in todo[n:])
                            dims = [left[jj + 2] - left[jj] for jj in range(2)]
                            gap = min(dims) - rest / max(dims)
                            cost += 3 * max(0, 1 - gap / reach)
                            # Estimate free edges after preserving all placed room portals.
                            cap = 0
                            cap = sum(dims) * 2 - sum(p.span(left, q[0]) for q in new.values())
                            cost += (
                                max(0, sum(math.sqrt(aim[x] / 2.7) for x in todo[n:]) - cap) / reach
                            )
                            if min(dims) > reach and gap >= reach * 0.75:
                                cost -= 0.5
                            cost += abs(n - len(todo) / 2) / len(todo)
                        if n == len(todo):
                            cost += abs(sum(map(p.size, free)) / aim[h] - 1)
                        options.append((cost, todo[n:], left, new, more))
        stats["legal"] += len(options)
        if not options:
            stats["empty"] += 1
        unique = {}
        for item in sorted(options, key=lambda x: x[0]):
            key = (
                item[2],
                tuple(item[4]),
                tuple(item[3][a][0] for a, _, _ in peers if a in item[3]),
            )
            unique.setdefault(key, item)
        return list(unique.values())

    def walk(todo, space, loc, turns):
        if not todo:
            yield loc | {h: turns + [space]}
            return
        if remaining[h] <= remaining["floor"]:
            return
        for rank, (_, rest, left, new, more) in enumerate(expand(todo, space, loc, turns)):
            if rank:
                stats["backtrack"] += 1
            yield from walk(rest, left, new, more)
            if not remaining["dfs"] or remaining[h] <= remaining["floor"] or rank >= 1:
                break

    yield from walk(order, r, {}, [])


def place(tree, zones, plate, grid, flag, mode, stats):
    remaining = dict.fromkeys(members, 2 * TRIES)
    remaining["dfs"] = mode != "greedy"
    remaining["floor"] = TRIES + TRIES // 2 if mode == "feedback" else 0
    order = sorted(members, key=lambda k: -len(members[k]))
    cache = {}

    def attempt(z):
        prior = {}
        for h in order:
            key = (
                h,
                z[h],
                tuple(
                    (t, z[t], repr(prior.get(x))) for t in sorted(adj[h]) for _, x, _ in cross[h, t]
                ),
            )
            if key not in cache:
                cache[key] = next(candidates(h, z, plate, grid, prior, stats, remaining), None)
            if not cache[key]:
                return h, None
            prior.update(cache[key])
        return None, prior

    failed, parts = attempt(zones)
    if failed and mode == "feedback":
        remaining["floor"] = TRIES
        cache.clear()
        stats["feedback"] += 1
        options = []
        for t in alternatives(tree, failed):
            trial = partition(t, plate, grid, flag)
            if stage(trial, plate) != "coarse" or trial[failed] == zones[failed]:
                stats["boundary_reject"] += 1
                continue
            options.append((pressure(trial), trial))
        for index, (_, trial) in enumerate(sorted(options, key=lambda a: a[0])):
            remaining["floor"] = max(0, TRIES - index * (TRIES // 2))
            if not remaining[failed]:
                break
            stats["recut"] += 1
            fail, parts = attempt(trial)
            if parts:
                stats["recovered"] += 1
                return None, parts, trial
            failed = fail
    return failed, parts, zones
