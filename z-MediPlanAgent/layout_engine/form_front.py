"""Repair a broken staff frontage, retaining every original access and all other wings."""

from itertools import permutations
from statistics import mean

from shapely import box, union_all
from .form_lines import bands, edges, spans
from .traffic import OPENINGS


def flank(project, g, pos, gate):
    """Search the unbranched strip between an exposed end and an inset staff entrance.

    Local coordinates increase from the free tip towards the core. A mirrored pod
    faces the very same staff passage. Only whole, rectangular, single-port pods
    are movable. No grafts across unrelated public branches.
    """
    raw = spans(pos["boxes"])
    front = gate["a"]
    u, f = pos["gates"][gate["id"]]
    normal = f % 2
    tang = 1 - normal
    tip = min([tang, tang + 2], key=lambda i: abs(10 * u - raw[front][i]))
    exposed, _ = edges(raw)
    if exposed.get((front, tip)) != raw[front][normal + 2] - raw[front][normal]:
        return
    sign = 1 if tip < 2 else -1
    outward = 1 if f >= 2 else -1

    def project_rect(r):
        x = sorted(v * sign for v in r[tang::2])
        y = sorted(v * outward for v in r[normal::2])
        return [x[0], y[0], x[1], y[1]]

    def world(r):
        q = [0] * 4
        q[tang::2] = sorted(sign * v / 10 for v in r[::2])
        q[normal::2] = sorted(outward * v / 10 for v in r[1::2])
        return q

    boxes = {k: project_rect(r) for k, r in raw.items()}
    line, lo, end, hi = boxes[front]
    port = round(10 * u * sign)
    units = bands(g)
    free = {}
    for group, keys in units.items():
        union = union_all([box(*boxes[k]) for k in keys])
        a, b, c, d = map(round, union.bounds)
        if b != hi or c > port or c <= line or not union.equals(union.envelope):
            continue
        external = [e for e in g["relations"] if e["type"] in OPENINGS and (e["a"] in keys) != (e["b"] in keys)]
        if len(external) == 1 and front in (external[0]["a"], external[0]["b"]):
            free[group] = (a, b, c, d)
    if not 2 <= len(free) <= 5:
        return
    moving = {k for group in free for k in units[group]}
    fixed = {k: r for k, r in boxes.items() if k not in moving and k != front}
    # The two fixed shoulders define the inner ends of the available strips.
    shoulders = []
    for upper in (True, False):
        occupied = [
            a for a, b, c, d in fixed.values() if c > line and a < end and (b == hi if upper else d == lo)
        ]
        if not occupied:
            return
        shoulders.append(min(occupied))
    if shoulders[0] < port:
        return
    margin = round(5 * gate["width"]) + 6

    def serve(k):
        return project["rooms"].get(k, {}).get("service")

    pairs = [(k, q) for k in sorted(moving) if serve(k) for q in fixed if serve(k) == serve(q)]

    def cost(arrangement, heads):
        # Prefer a common return at the entrance and neighbours serving the same department.
        offset = abs(heads[0] - 2 * margin - heads[1])
        detour = (
            mean(abs(arrangement[k][0] + arrangement[k][2] - fixed[q][0] - fixed[q][2]) / 2 for k, q in pairs)
            if pairs
            else 0
        )
        return round(offset + detour, 3)

    oldcost = cost(boxes, [min(b[0] for b in free.values()), shoulders[1]])
    choices = []
    for order in permutations(sorted(free)):
        for n in range(1, len(order) + 1):
            heads = shoulders.copy()
            new = {}
            for idx, group in enumerate(order):
                side = int(idx >= n)
                a, b, c, d = free[group]
                shift = heads[side] - c
                heads[side] += a - c
                for k in units[group]:
                    x, y, z, h = boxes[k]
                    if side:
                        y, h = lo + hi - h, lo + hi - y
                    new[k] = [x + shift, y, z + shift, h]
            entry = heads[0] - margin
            outer = min(entry - margin, heads[1])
            if outer < line or not entry < end - margin:
                continue
            if any(
                a < z and x < c and b < h and y < d
                for x, y, z, h in new.values()
                for a, b, c, d in fixed.values()
            ):
                continue
            score = cost(new, heads)
            if score >= oldcost:
                continue
            new[front] = [outer, lo, end, hi]
            choices.append((score, order, n, new, entry))
    if not choices:
        return
    score, order, n, new, entry = min(choices, key=lambda c: c[:3])
    candidate = dict(
        boxes=pos["boxes"] | {k: world(r) for k, r in new.items()},
        gates=pos["gates"] | {gate["id"]: [entry * sign / 10, f]},
    )
    return candidate, dict(
        gate=gate["id"],
        upper=order[:n],
        opposite=order[n:],
        moved=sorted(new),
        before=oldcost,
        after=score,
        alternatives=len(choices),
    )


def return_wall(g, pos, gate):
    """Fit a service entrance to the end of its occupied frontage, on the same face.

    A doorway trapped between a leaf and its neighbours may exchange places with
    the leaf. A free overhang can move to the last supported bay. Recheck the
    outdoor approach and every cut, including the door to the translated room.
    """
    raw = spans(pos["boxes"])
    k = gate["a"]
    r = raw[k]
    u, f = pos["gates"][gate["id"]]
    j = 1 - f % 2
    tip = min((j, j + 2), key=lambda i: abs(r[i] - 10 * u))
    sign = 1 if tip == j + 2 else -1
    face, _ = edges(raw)
    if face.get((k, tip)) != r[f % 2 + 2] - r[f % 2]:
        return
    u = sign * round(10 * u)
    pad = round(5 * gate["width"]) + 6
    occupied = []
    for a, b in raw.items():
        if b[(f + 2) % 4] != r[f] or b[j + 2] <= r[j] or b[j] >= r[j + 2]:
            continue
        occupied.append((*sorted(sign * v for v in b[j::2]), a))
    shoulder = max((hi for lo, hi, a in occupied if hi <= u - pad), default=None)
    if shoulder is None:
        return
    outer = [(lo, hi, a) for lo, hi, a in occupied if lo >= u + pad]
    updates = {}
    if len(outer) == 1:
        lo, hi, a = outer[0]
        peers = [e for e in g["relations"] if e["type"] in OPENINGS and a in (e["a"], e["b"])]
        if len(peers) != 1 or k not in (peers[0]["a"], peers[0]["b"]):
            return
        if len(bands(g).get(g["nodes"][a]["group"], [])) != 1:
            return
        slide = sign * (shoulder - lo)
        moved = raw[a].copy()
        for d in (j, j + 2):
            moved[d] += slide
        updates[a] = moved
        shoulder += hi - lo
    elif outer:
        return
    end = shoulder + 2 * pad
    if not updates and r[tip] * sign <= end:
        return
    front = r.copy()
    front[tip] = sign * end
    updates[k] = front
    # A shifted wall may not cross an occupied box or lose another frontage.
    frame = raw | updates
    for a, v in updates.items():
        if v[j] >= v[j + 2]:
            return
        for b, t in frame.items():
            if a != b and all(max(v[i], t[i]) < min(v[i + 2], t[i + 2]) for i in (0, 1)):
                return
    revised = {a: [v / 10 for v in b] for a, b in updates.items()}
    return dict(boxes=pos["boxes"] | revised, gates=pos["gates"] | {gate["id"]: [sign * (end - pad) / 10, f]})
