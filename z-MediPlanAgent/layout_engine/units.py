"""Room faces in decimetres. A state is a pair of occupied lengths, never a site layout."""

from math import ceil

from .packing import Conflict, chains, distribute
from .packing import widths


def quality(r, spec, w, depth, priority):
    """Relative net error and symmetric shape before fitting the structural grid."""
    x, y = w - 2, depth - 2
    error = abs(x * y / (100 * r["area"]) - 1)
    aspect = max(x, y) / min(x, y)
    excess = max(0, aspect / spec["aspect"] - 1)
    strength = 2 if spec["kind"] == "consultation" else 1
    if priority == "capacity" and r["places"] > 1:
        strength *= 1.4
    return round(strength * (55 * error + 70 * excess**2 + 6 * excess))


def depth_pairs(row, depth, mode):
    single = row["load"] != "both"
    values = [depth + t for t in (0, -3, 3, -6, 6, -10, 10, -14, 14, -18, 18)]
    if not single:
        if mode == "split":
            for d in (42, 48, 54, 60):
                yield d, min(110, 2 * depth - d + 10)
        if mode == "compact":
            yield from ((d, d) for d in values if 36 <= d <= 86)
        # Occupy the same overall span as a shallow/deep pair, in either orientation.
        for a, b in (
            (62, 82),
            (66, 86),
            (58, 78),
            (60, 72),
            (54, 66),
            (48, 60),
            (44, 54),
            (40, 48),
            (68, 94),
            (70, 102),
            (64, 76),
            (56, 86),
            (66, 80),
            (46, 106),
            (52, 108),
            (42, 92),
            (46, 96),
            (40, 84),
            (50, 90),
        ):
            if abs((a + b) / 2 - depth) <= 21:
                yield a, b
    if single or mode != "compact":
        for d in values:
            if 36 <= d <= 86:
                yield (d, d)


def folded(p, part, depth, specs, priority):
    """Two frontages onto a perpendicular spur. Preserve the common width interval."""
    a, b = part
    left, right = p["rooms"][a], p["rooms"][b]
    best = None
    for cut in range(ceil(left["short"] * 10) + 2, depth - ceil(right["short"] * 10) - 1):
        front, back = widths(left, cut), widths(right, depth - cut)
        if not front or not back:
            continue
        lo, hi = max(front[0], back[0]), min(front[1], back[1])
        if hi < lo:
            continue
        score = quality(left, specs[a], lo, cut, priority) + quality(
            right, specs[b], lo, depth - cut, priority
        )
        candidate = (score, lo, hi, cut)
        if best is None or candidate < best:
            best = candidate
    return best


def unit(p, services, depths, load):
    rooms, care = p["rooms"], p["care"]
    specs = care["rooms"]
    keys = [k for s in services for k, r in rooms.items() if r["service"] == s]
    parts = chains(keys, care.get("chains", []))
    turns = {frozenset((e["a"], e["b"])) for e in care.get("links", []) if e["mode"] == "return"}
    # Keep each authored chain together, and place the waiting face amongst its own rooms.
    if care.get("centre"):
        for s in services:
            subset = [t for t in parts if rooms[t[0]]["service"] == s]
            for part in subset:
                if any(specs[k]["kind"] == "hall" for k in part):
                    start = parts.index(subset[0])
                    parts.remove(part)
                    parts.insert(start + len(subset) // 2, part)
                    break
    pockets = {}
    sizes, costs = [], []
    for d in depths:
        bounds = {k: widths(rooms[k], d) for k in keys}
        if care["version"] >= 2:
            for k in care.get("windows", []):
                if bounds.get(k):
                    lo, hi = bounds[k]
                    bounds[k] = (max(34, lo), hi) if hi >= 34 else None
        sizes.append(bounds)
        costs.append(
            {
                k: quality(rooms[k], specs[k], pair[0], d, care["priority"])
                for k, pair in bounds.items()
                if pair
            }
        )
    sides = {"front": [0], "back": [1], "both": [0, 1]}[load]
    # Keep alternatives with distinct widths, limiting the frontier on large briefs.
    # Values carry quality, available upper bounds and ordered chunks on both sides.
    states = {(0, 0): (0, 0, 0, (), ())}
    for part in parts:
        choices = []
        turn = frozenset(part) in turns
        for i in sides:
            if turn:
                pair = folded(p, part, depths[i], specs, care["priority"])
                if pair:
                    cost, lo, hi, cut = pair
                    spur = care.get("spur", 26)
                    pockets[i, part[0]] = (part[1], cut, spur, cost)
                    sizes[i][part[0]] = (lo + spur, hi + spur)
                    choices.append((i, lo + spur, hi + spur, cost))
                continue
            if not all(sizes[i][k] for k in part):
                continue
            lo, hi = [sum(sizes[i][k][j] for k in part) for j in (0, 1)]
            cost = sum(costs[i][k] for k in part)
            choices.append((i, lo, hi, cost))
        if not choices:
            raise Conflict("no feasible depth", part, depths)
        nxt = {}
        for (x, y), (q, mx, my, a, b) in states.items():
            for i, lo, hi, cost in choices:
                pos = (x, y + lo) if i else (x + lo, y)
                state = (
                    (q + cost, mx, my + hi, a, b + (part,)) if i else (q + cost, mx + hi, my, a + (part,), b)
                )
                prev = nxt.get(pos)
                if (
                    prev is None
                    or state[0] < prev[0]
                    or (state[0] == prev[0] and min(state[1:3]) > min(prev[1:3]))
                ):
                    nxt[pos] = state
        if len(nxt) > 60:
            keep = sorted(nxt, key=lambda xy: nxt[xy][0] + sum(xy) * 0.32 + abs(xy[0] - xy[1]) * 0.4)
            nxt = {xy: nxt[xy] for xy in keep[:60]}
        states = nxt
    best = None
    for (x, y), (q, mx, my, a, b) in states.items():
        length = max(x, y)
        cap = min(mx, my) if len(sides) == 2 else max(mx, my)
        if length > cap:
            continue
        waste = abs(x - y) if len(sides) == 2 else 0
        score = q + 0.45 * length + waste * 0.8
        if best is None or score < best[0]:
            best = (score, length, cap, a, b)
    if not best:
        raise Conflict("no balanced unit", services, depths)
    _, length, cap, a, b = best
    bands, ranges, q, used = [], {}, 0, {}
    for side, blocks in enumerate((a, b)):
        if care.get("focus"):
            # Only reorder within a service. Keep authored work chains contiguous.
            visits = care["visits"]
            anchor = care["focus"]

            def attraction(part):
                return sum(visits.get(k, 0) for k in part)

            ordered = []
            for s in services:
                group = [v for v in blocks if rooms[v[0]]["service"] == s]
                group.sort(key=attraction, reverse=True)
                if anchor == "end":
                    group.reverse()
                elif anchor == "centre":
                    group = group[1::2][::-1] + group[::2]
                ordered.extend(group)
            blocks = ordered
        if care.get("lobby_side"):
            # Move a complete chain to the lobby wall, preserving required common walls.
            requested = set(care["lobby_doors"])
            targets = [part for part in blocks if requested.intersection(part)]
            if targets:
                if len(targets) > 1 or len(requested.intersection(targets[0])) > 1:
                    raise Conflict("only one lobby frontage per bank", targets)
                part = targets[0]
                if (side, part[0]) in pockets or not requested.intersection((part[0], part[-1])):
                    raise Conflict("lobby room must end a chain", part)
                blocks = list(blocks)
                blocks.remove(part)
                end = care["lobby_side"] == "end"
                if part[-1 if end else 0] not in requested:
                    part = part[::-1]
                blocks.insert(len(blocks) if end else 0, part)
        band = []
        for block in blocks:
            if (side, block[0]) in pockets:
                used[block[0]] = pockets[side, block[0]]
                band.append(block[0])
            else:
                band.extend(block)
        bands.append(band)
        if band:
            ranges.update({k: sizes[side][k] for k in band})
            for k, w in zip(band, distribute(length, [ranges[k] for k in band]), strict=True):
                q += (
                    used[k][3]
                    if k in used
                    else quality(rooms[k], specs[k], w, depths[side], care["priority"])
                )
    return length, cap, (bands, ranges, q, used)


def faces(p, groups, row, depths):
    """Adjust the corridor offset between public nodes, keeping a continuous outer wall."""
    care = p["care"]
    first = row["parts"].index(groups)
    if care.get("lobby_doors") and "@main" in row["parts"]:
        lobby = row["parts"].index("@main")
        if abs(first - lobby) == 1:
            care = care | dict(lobby_side="end" if first < lobby else "start")
            p = p | dict(care=care)
    if care.get("flow"):
        focus = "end" if first == 0 else "start" if first == len(row["parts"]) - 1 else "centre"
        p = p | dict(care=care | dict(focus=focus))
    if not care.get("variable") or row["load"] != "both":
        return unit(p, groups, depths, row["load"])
    best = None
    for delta in (0, -5, 5):
        pair = depths[0] + delta, depths[1] - delta
        if min(pair) < 36:
            continue
        try:
            lo, hi, data = unit(p, groups, pair, row["load"])
        except Conflict:
            continue
        penalty = lo + 2 * data[2] + abs(delta)
        if best is None or penalty < best[0]:
            best = penalty, lo, hi, (*data, pair)
    if best is None:
        raise Conflict("incompatible depths and work interfaces", groups)
    return best[1:]
