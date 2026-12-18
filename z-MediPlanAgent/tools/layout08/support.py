"""Allocate secondary uses to feasible residual parcels, preserving one controlled network."""

from .cells import divide, total


def pack(rows, height, rng):
    chosen = None
    for _ in range(20):
        rng.shuffle(rows)
        n = min(range(1, len(rows)), key=lambda k: abs(total(rows[:k]) - total(rows) / 2))
        sides = rows[:n], rows[n:]
        splits = [divide(r, height) for r in sides]
        if not all(splits):
            continue
        first, second = splits
        if first[0] > second[0]:
            sides = sides[::-1]
            first, second = second, first
        score = abs(4800 - second[0]) + abs(4800 - first[0])
        if not chosen or score < chosen[0]:
            chosen = score, sides, first, second
    if chosen:
        _, sides, first, second = chosen
        return sides, first, second


def infill(block, z, occupants, rear, rng):
    """Attempt to use both re-entrant corners for teams instead of extending the building."""
    if len(z.back) < 8 or len(occupants) != 2:
        return False
    edges = [y + p.width for i, p, y in occupants]
    end = block.height + rear.height
    heights = [end - v for v in edges]
    # When lateral clinical circulation reaches the seam, reserve a short protected turn
    # before solving the area allocation. Its door still depends on the realized contact.
    taps = []
    for i, p, y in occupants:
        values = [
            (a, b, c, d)
            for k, (a, b, c, d) in p.parts
            if k.startswith("pod") and ((i == 0 and c == p.width) or (i == 1 and a == 0))
        ]
        dist = max((d for a, b, c, d in values), default=0)
        taps.append(dist if heights[i] >= 12400 and dist and rng.random() < 0.78 else 0)
        if taps[i]:
            heights[i] -= 2450
    if min(heights) < 6300:
        return False
    # The achievable load is proportional to the available length of the two seams.
    groups = [
        z.pods.index(next(p for p in z.pods if p.hall.node == c.host))
        if any(p.hall.node == c.host for p in z.pods)
        else -1
        for i, c, y in occupants
    ]
    preference = [z.pods[i].hall.group if i >= 0 else None for i in groups]
    services = sorted(
        z.back, key=lambda r: (r.group == preference[1], r.group != preference[0], r.group)
    )
    target = total(services) * heights[0] / sum(heights)
    cut = min(range(3, len(services) - 2), key=lambda k: abs(total(services[:k]) - target))
    fits = [pack(rows, h, rng) for rows, h in zip((services[:cut], services[cut:]), heights)]
    if not all(fits):
        return False
    host = "returnway"
    block.names[host] = "医务内廊"
    ports = []
    for i, (sides, first, second) in enumerate(fits):
        # Continuous traffic crosses the two upper corners and can tap exposed local passages.
        base = block.width if i else 0
        anchor = base + second[0] if i else base - second[0] - 3000
        outer = anchor + 3000 if i else anchor - first[0]
        inner = base if i else anchor + 3000
        y = edges[i]
        if taps[i]:
            remote = base + taps[i] if i else base - taps[i]
            a = min(remote, anchor, base)
            block.put(host, a, y, max(remote, anchor + 3000, base) - a, 2450)
            y += 2450
        block.put(host, anchor, y, 3000, heights[i])
        block.suite(sides[0], outer, y, first, host, True)
        block.suite(sides[1], inner, y, second, host, True)
        ports.append(anchor)
    block.put(host, ports[0], end, ports[1] + 3000 - ports[0], 2800)
    for i, role in enumerate(k for k in z.roles if k != "patient"):
        block.entrance(z.roles[role], role, ports[i], end + 2800, 3000, 3200, True)
        block.links[-1] = (block.links[-1][0], host)
    block.note["infill"] = dict(depths=heights, split=cut, taps=taps)
    return True
