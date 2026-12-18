"""Explore catchment allocations and orthogonal cuts without specifying an outline."""

from collections import defaultdict
from functools import lru_cache
from random import Random


from tools.layout07.districts import divide as allocate, Districts, Pod
from .cells import Block, admissible, area, chamber, divide, total


def districts(project, brief):
    source = allocate(project, brief, "shared")
    by = defaultdict(list)
    for p in source.pods:
        for r in p.members:
            if r.kind != "consultation":
                by[r.group].append(r)
    back = source.back
    pods = [
        Pod(p.hall, [r for r in p.members if r.kind == "consultation"], p.mandatory) for p in source.pods
    ]
    for group, rows in by.items():
        # Preserve whole schedule rows and prefer patients' service catchment over global balance.
        def loss(p):
            return (group not in {p.hall.group, *(r.group for r in p.members)}, p.area)

        min(pods, key=loss).members.extend(rows)
    return Districts(pods, source.plaza, back, source.roles)


def assignment(members, rng):
    rows = defaultdict(list)
    for r in members:
        rows[r.node].append(r)
    singles = [xs[0] for xs in rows.values() if len(xs) == 1]
    rng.shuffle(singles)
    station = next((r for r in singles if r.kind == "nurse_station"), None)
    if station:
        singles.remove(station)
    small = [v for v in rows.values() if v[0].kind == "consultation" and len(v) <= 2]
    immediate = rng.choice(small) if small and rng.random() < 0.63 else []
    flanks = [[station] if station else [], immediate.copy()]
    if not immediate and singles and rng.random() < 0.9:
        flanks[1].append(singles.pop())
    if len(immediate) == 2 and singles and rng.random() < 0.83:
        flanks[0].append(singles.pop())
    rng.shuffle(flanks)
    rest = [r for r in members if r not in flanks[0] + flanks[1]]
    return flanks, rest


def frontage(hall, sides, rng):
    # Propagate competing depth bounds back to the waiting hall before cutting the rear parcel.
    h = rng.randrange(6800, 8351, 25) if max(map(len, sides)) >= 2 else rng.randrange(4800, 6001, 25)
    w = round(area(hall) / h)
    if not admissible(hall, w, h):
        return
    flank = [divide(rows, h) if rows else (0, [0]) for rows in sides]
    if not all(flank):
        return
    a = flank[0][0]
    return a + w + flank[1][0], h, (a, a + w), flank


def branches(rest, width, rng):
    single = [r for r in rest if r.kind not in ("consultation", "nurse_station", "laboratory")]
    rng.shuffle(single)
    ends = [single.pop() if single and rng.random() < 0.38 else None for _ in range(2)]
    rest = [r for r in rest if r not in ends]
    if not rest:
        return
    rng.shuffle(rest)
    # Prefer exterior walls for consultations. A second population relaxes that preference.
    if rng.random() < 0.76:
        rest.sort(key=lambda r: r.kind != "consultation")
    target = (width - sum(area(r) / 7350 for r in ends if r)) * rng.randint(4150, 5250)
    n = min(range(1, len(rest) + 1), key=lambda i: abs(total(rest[:i]) - target))
    far = rest[:n]
    rng.shuffle(far)
    near = rest[n:]
    if not near:
        return [[], []], far, ends
    # A single sided recess yields an elbow. Otherwise choose a balanced cut or an offset.
    rng.shuffle(near)
    if rng.random() < 0.4:
        near.sort(key=lambda r: r.kind == "consultation")
    k = rng.randint(0, len(near))
    if len(near) >= 2 and rng.random() < 0.8:
        k = len(near) // 2
    if len(near) >= 4:
        k = min(range(1, len(near)), key=lambda i: abs(total(near[:i]) - total(near) / 2))
    return [near[:k][::-1], near[k:]], far, ends


def penalty(p, hall, rooms):
    shapes = {k: b for k, b in p.parts}
    a, _, b, _ = shapes[hall.id]
    gap = 0
    dist = 0
    for r in rooms:
        u, v, s, t = shapes[r.id]
        if r.kind == "consultation":
            dist = max(dist, (abs(u + s - a - b) / 2 + v) / 1000)
        if r.kind != "consultation":
            gap += max(0, max((s - u) / (t - v), (t - v) / (s - u)) - 1.7)
    traffic = (p.width * p.height - total(rooms) - area(hall)) / 1e6
    return round(dist + traffic * 0.12 + gap + 0.45 * abs(p.width - p.height) / 1000, 3)


@lru_cache(256)
def generate(index, hall, members, seed):
    rng = Random(seed)
    best = {}
    key = "pod" + str(index)
    for _ in range(4000):
        sides, rest = assignment(members, rng)
        if not rest:
            continue
        front = frontage(hall, sides, rng)
        if not front:
            continue
        w, h, port, flank = front
        pack = branches(rest, w, rng)
        if not pack:
            continue
        p = chamber(w, *pack, rng.choice((2450, 2650, 3000, 3300)), h, port, rng, key)
        if not p:
            continue
        p.host = hall.node
        p.names[key] = "诊区内廊"
        p.links.append((hall.node, key))
        p.put(hall.id, port[0], 0, port[1] - port[0], h)
        for bank, x, split in zip(sides, (0, port[1]), flank):
            p.suite(bank, x, 0, split, hall.node, vertical=True)
        n = sum(r.kind == "consultation" for r in sides[0] + sides[1])
        score = penalty(p, hall, members)
        p.note.update(direct=n, score=score, sides=[len(g) for g in sides])
        kind = (n, tuple(bool(v) for v in p.note["arms"]), tuple(p.note["returns"]), w // 2500)
        if kind not in best or score < best[kind].note["score"]:
            best[kind] = p
        if len(best) >= 22:
            break
    return sorted(best.values(), key=lambda p: p.note["score"])


def options(index, pod):
    # A vertical core pair can open onto an intermediate landing. Do not treat it as
    # clinical accommodation, nor claim that the landing establishes an egress route.
    core = [r for r in pod.members if r.kind == "vertical_core"]
    other = tuple(r for r in pod.members if r not in core)
    pool = []
    for offset in (0, 173, 357, 641):
        pool.extend(generate(index, pod.hall, other, 119 + index + offset))
        if len(pool) >= 6:
            break
    pool.sort(key=lambda p: p.note["score"])
    if not core:
        from .elbow import elbow

        turns = elbow(index, pod.hall, other, 201 + index)
        return pool[:4] + turns[:2] + pool[4:] + turns[2:]
    fitted = []
    for child in pool:
        h = 5000
        widths = [round(area(r) / h) for r in core]
        if child.width - sum(widths) < 2300:
            continue
        split = len(core) // 2
        u, v = sum(widths[:split]), child.width - sum(widths[split:])
        key = "landing" + str(index)
        p = Block(child.width, child.height + h, key, names={key: "交通前室"}, note=child.note)
        p.put(key, u, 0, v - u, h)
        p.place(child, 0, h)
        for j, (room, w) in enumerate(zip(core, widths)):
            x = sum(widths[:j]) if j < split else v + sum(widths[split:j])
            p.put(room.id, x, 0, w, h)
            p.links.append((key, room.node))
        fitted.append(p)
    return fitted
