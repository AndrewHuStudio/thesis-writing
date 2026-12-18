"""Derive a setback around a measured site exclusion when ordinary positions fail."""

from random import Random
from shapely import box, union_all
from shapely.affinity import rotate
from tools.layout_design import polygon
from tools.layout08.cells import Block
from tools.layout08.search import pose
from .services import arrival
from .frame import geometry, loss
from .shoulder import orient


def around(z, choices, rear, service, domain, log):
    # Work in a frame with the public arrival edge facing south.
    rng = Random(9123)
    fixed = service["fixed_objects"]
    if not fixed or len(choices) < 3:
        return []
    available = [v for v in rear if v.note.get("lanes", 0) >= 2]
    if not available:
        return []
    import numpy as np

    target = np.array([z.roles["patient"]["point"]])
    rotation = min(
        range(4),
        key=lambda k: abs(rotate(domain, -90 * k, origin=(0, 0)).bounds[1] - pose(target, -k % 4)[0, 1]),
    )
    site = rotate(domain, -90 * rotation, origin=(0, 0))
    lower, bottom, upper, top = site.bounds
    allowed = site.buffer(1e-7)
    result = []
    bank = list(range(len(choices)))
    for obj in fixed:
        obstacle = rotate(polygon(obj), -90 * rotation, origin=(0, 0))
        if not obstacle.equals(obstacle.envelope):
            continue
        lo, base, hi, end = [round(m * 1000) for m in obstacle.bounds]
        for _ in range(1050):
            rng.shuffle(bank)
            count = len(bank) // 2
            back = rng.choice(available)
            # One access-controlled aisle along the exclusion. Its width does not
            # increase when the constraint gets larger.
            depth = 3300
            passage = 2450
            start = base - rng.choice([300, 750, 1400, 2200])
            x = lo - 300
            width = hi - lo + 600
            u, v = x - passage, x + width
            row_a, row_b = [], []
            for j, i in enumerate(bank[:count]):
                left = j % 2 == 0
                avail = (
                    [p for p in choices[i] if u - p.width >= lower * 1000]
                    if left
                    else [p for p in choices[i] if v + p.width <= upper * 1000]
                )
                avail = [
                    p
                    for p in avail
                    if allowed.covers(
                        box(
                            (u - p.width if left else v) / 1000,
                            start / 1000,
                            (u if left else v + p.width) / 1000,
                            (start + p.height) / 1000,
                        )
                    )
                ]
                if not avail:
                    break
                p = rng.choice(avail)
                if left:
                    u -= p.width
                    row_a.append((p, u))
                else:
                    row_a.append((p, v))
                    v += p.width
            if len(row_a) != count:
                continue
            h = max([end + 300] + [start + p.height for p, _ in row_a])
            if h - start > 1.85 * (end - base) or h + back.height + 3150 > top * 1000:
                continue
            offset = (
                x + width - rng.randrange(width, back.width - passage + 1)
                if back.width >= width + passage
                else u
            )
            if (
                offset > x - passage
                or offset + back.width < x + width
                or not allowed.covers(
                    box(offset / 1000, h / 1000, (offset + back.width) / 1000, (h + back.height) / 1000)
                )
            ):
                continue
            for i in bank[count:]:
                fit = [p for p in choices[i] if start - depth - p.height >= bottom * 1000]
                if not fit:
                    break
                row_b.append(rng.choice(fit))
            if len(row_b) != len(bank) - count:
                continue
            target = v - u - sum(p.width for p in row_b)
            front = arrival(z, target, rng.random() < 0.5)
            if not front:
                continue
            row_b.insert((len(row_b) + rng.randrange(2)) // 2, front)
            span = sum(p.width for p in row_b)
            begin = max(round(lower * 1000), min(round(upper * 1000) - span, (v + u - span) // 2))
            b = Block(max(v, begin + span) - min(u, begin), depth, "foyer", names={"foyer": "门诊大厅"})
            b.put("foyer", min(u, begin), start - depth, b.width, depth)
            for p, at in row_a:
                b.place(p, at, start)
            at = begin
            for p in row_b:
                if p is front:
                    b.place(front, at, start - depth - p.height)
                    b.links.pop()
                else:
                    b.place(p, at, start - depth - p.height, 2)
                at += p.width
            b.put("returnway", x - passage, start, passage, h - start)
            b.place(back, offset, h)
            orient(b, z)
            b.note = dict(
                north=[p.host for p, _ in row_a],
                south=[p.host for p in row_b],
                turn_in=[],
                depth=depth,
                span=b.width,
                reserve=obj["id"],
                back=back.note,
                cells={p.host: p.note for p in [*[t[0] for t in row_a], *row_b] if p is not front},
            )
            m = geometry(b, z)
            if not m or m["inside"] <= 0 or abs(m["inside"] - width * (h - start) * 1e-6) > 0.001:
                continue
            mass = union_all([box(*(v * 0.001 for v in rect)) for _, rect in b.parts])
            if not allowed.covers(mass):
                continue
            m["unassigned"] = round(m["inside"] - obstacle.area, 6)
            b.note["outline"] = m
            score = loss(m) + 0.07 * (m["inside"] - obstacle.area)
            result.append((score, b, [0.0, 0.0], rotation))
            if len(result) >= 28:
                break
    log["fixed_solutions"] = len(result)
    return sorted(result, key=lambda r: r[0])
