"""Solve service cuts against perimeter and shared-party-wall requests in integer mm."""

from random import Random
from tools.layout08.cells import Block, admissible, area, total, divide


def arrival(z, target, mirror=False):
    """The entrance is bounded. Recover the depth of the real counter / pharmacy front."""
    rows = sorted(z.plaza, key=lambda r: r.kind == "pharmacy")
    left = [r for r in rows if r.kind == "registration"]
    right = [r for r in rows if r.kind != "registration"]
    if mirror:
        left, right = right[::-1], left[::-1]
    trials = []
    for d in range(4200, 6201, 50):
        pieces = [round(area(r) / d) for r in rows]
        if not all(admissible(r, w, d) for r, w in zip(rows, pieces)):
            continue
        w = max(3400, min(4850, target - sum(pieces)))
        span = sum(pieces) + w
        trials.append((abs(span - target) * 10 + abs(w - 4100) + abs(d - 5000) * 0.3, span, d, w))
    if not trials:
        return
    _, span, d, w = min(trials)
    p = Block(span, d, "foyer")
    x = 0
    for items in [left, right]:
        for r in items:
            a = round(area(r) / d)
            p.put(r.id, x, 0, a, d)
            p.links.append((r.node, p.host))
            x += a
        if items is left:
            p.entrance(z.roles["patient"], "patient", x, 0, w, d, False)
            x += w
    return p


def load(block, rows, div, x, y, split, cut):
    d, cuts = div
    for i, (r, a, b) in enumerate(zip(rows, cuts, cuts[1:])):
        block.put(r.id, x + a + (cut if i >= split else 0), y, b - a, d)
        block.links.append((block.host, r.node))


def transverse(rows, roles, rng):
    """A two-sided controlled passage meets the public space via a single throat.
    The rear door(s) use regular frontage instead of projecting from the envelope.
    """
    best = {}
    for it in range(420):
        group = rows.copy()
        rng.shuffle(group)
        group.sort(key=lambda r: r.group, reverse=bool(it % 2))
        n = round((len(rows) + 1 - len(roles)) / 2) + rng.choice([-1, 0, 0, 1])
        first, second = group[:n], group[n:]
        if not first or not second:
            continue
        w = (
            round((total(group) / 4600 + 2600 + 3200 * len(roles)) / 200) * 100
            + rng.randint(-12, 12) * 125
        )
        throat = rng.choice([2400, 2550, 2650])
        exit_width = rng.choice([3000, 3200, 3300])
        one = divide(first, w - throat)
        two = divide(second, w - exit_width * len(roles))
        if not (one and two and 3500 <= one[0] <= 5450 and 3500 <= two[0] <= 5450):
            continue
        depth = one[0] + two[0] + 2650
        p = Block(w, depth, "returnway", names={"returnway": "医务内廊"})
        # Alternate between a central and an edge link, so an adjacent inner
        # passage can acquire a direct employee door at a shared boundary.
        k = rng.choice([0, n, n // 2])
        p.put(p.host, one[1][k], 0, throat, one[0])
        load(p, first, one, 0, 0, k, throat)
        p.put(p.host, 0, one[0], w, 2650)
        y = one[0] + 2650
        if roles:
            p.entrance(roles[0][1], roles[0][0], 0, y, exit_width, two[0], True)
        load(p, second, two, exit_width if roles else 0, y, len(second), 0)
        if len(roles) > 1:
            p.entrance(roles[1][1], roles[1][0], w - exit_width, y, exit_width, two[0], True)
        p.note = dict(section="cross", front=n, throat=k)
        best[w // 750, k == 0, k == n] = p
    return list(best.values())


def fingers(rows, roles, rng):
    """Divide long rear frontages into team lanes; solve each depth with a common boundary."""
    best = {}
    for _ in range(300):
        groups = rows.copy()
        rng.shuffle(groups)
        groups.sort(key=lambda r: r.group, reverse=bool(rng.randrange(2)))
        n = max(1, round(len(rows) / rng.choice([8.5, 10, 11.5])))
        if n < len(roles) or n * 4 > len(rows):
            continue
        size = round((total(groups) / n / 2 / 4550) / 250) * 250 + rng.randint(-4, 4) * 250
        if size < 6900:
            continue
        # Form equal-length slots. Each flank has its own depth.
        batches = [
            groups[round(i * len(groups) / (n * 2)) : round((i + 1) * len(groups) / (n * 2))]
            for i in range(n * 2)
        ]
        div = [divide(v, size) for v in batches]
        if not all(d and 3050 <= d[0] <= 5500 for d in div):
            continue
        base = 2600 if n > 1 else 0
        passage = 2800
        w = sum(d[0] for d in div) + n * passage
        p = Block(w, base + size, "returnway", names={"returnway": "医务内廊"})
        if base:
            p.put(p.host, 0, 0, w, base)
        x = 0
        for j in range(n):
            p.suite(batches[2 * j], x, base, div[2 * j], p.host, True)
            x += div[2 * j][0]
            role = next((r for k, r in enumerate(roles) if j == (n - 1 if k else 0)), None)
            p.put(p.host, x, base, passage, size)
            if role:
                p.entrance(role[1], role[0], x, base + size, passage, 3150, True)
            x += passage
            p.suite(batches[2 * j + 1], x, base, div[2 * j + 1], p.host, True)
            x += div[2 * j + 1][0]
        p.note = dict(section="team", lanes=n, length=size)
        best[w // 700, n] = p
    return list(best.values())


def staff(z):
    roles = [(k, v) for k, v in z.roles.items() if k != "patient"]
    rng = Random(4001 + len(z.back))
    # Do not allow a support row to grow without bound as area increases.
    across = transverse(z.back, roles, rng) if len(z.back) <= 16 else []
    return across + fingers(z.back, roles, rng) + integrated(z.back, roles)


def integrated(rows, roles):
    """Embed staff and delivery doors in the same edge as their adjoining useful rooms."""
    if not roles:
        return []
    rng = Random(2321)
    result = {}
    for _ in range(460):
        n = max(2, round(len(rows) / rng.choice([8, 10, 12])))
        # Each exterior door displaces one real room from that flank. Re-solve the
        # remaining partitions for the common end plane without changing its net area.
        groups = rows.copy()
        rng.shuffle(groups)
        groups.sort(key=lambda r: r.group, reverse=bool(rng.randrange(2)))
        outer = [0, 2 * n - 1] if len(roles) == 2 else [0]
        H = (
            round(((total(rows) + len(roles) * 8820000) / (n * 2 * 4350)) / 250) * 250
            + rng.randrange(-4, 5) * 250
        )
        counts = [(len(rows) + len(roles)) // (n * 2)] * (n * 2)
        for j in rng.sample(range(2 * n), (len(rows) + len(roles)) % (n * 2)):
            counts[j] += 1
        bands = []
        for i, num in enumerate(counts):
            count = num - (i in outer)
            if count <= 0:
                break
            team = groups[:count]
            groups = groups[count:]
            gate = round(H * 8820000 / (total(team) + 8820000)) if i in outer else 0
            split = divide(team, H - gate)
            if not split or not 3050 <= split[0] <= 5350:
                break
            if gate and (gate < 1850 or split[0] < 2900):
                break
            bands.append((team, gate, split))
        if len(bands) != 2 * n or groups:
            continue
        w = sum(s[2][0] for s in bands) + 2800 * n
        p = Block(w, H + 2600, "returnway", names={"returnway": "医务内廊"})
        p.put(p.host, 0, 0, w, 2600)
        x = 0
        for i, (team, gate, split) in enumerate(bands):
            p.suite(team, x, 2600, split, p.host, True)
            if gate:
                role, anchor = roles[outer.index(i)]
                p.entrance(anchor, role, x, p.height - gate, split[0], gate, True)
            x += split[0]
            if not i % 2:
                p.put(p.host, x, 2600, 2800, H)
                x += 2800
        p.note = dict(section="flush", lanes=n, length=H)
        result[w // 700, n] = p
    return list(result.values())
