"""An adjacent-face decomposition: turn between arrival and the local treatment area."""

from random import Random
from functools import lru_cache
from .cells import area, Block, divide, chamber
from .clusters import branches, penalty, assignment


@lru_cache(128)
def elbow(index, hall, members, seed):
    rng = Random(seed)
    best = {}
    key = "pod" + str(index)
    for _ in range(4500):
        # Fit two adjacent edges of the hall. Its third edge and the depth of the first
        # compartment jointly define the available span for the recursively cut remainder.
        sides, rest = assignment(members, rng)
        if not sides[0] or not sides[1] or not rest:
            continue
        back, side = sides
        if rng.random() < 0.45:
            extra = [r for r in rest if r.kind != "consultation"]
            if extra:
                r = rng.choice(extra)
                back.append(r)
                rest.remove(r)
        width = rng.randrange(7150, 11301, 25)
        h = round(area(hall) / width)
        if abs(width * h - area(hall)) > 4999 or h < 4600:
            continue
        flank = divide(side, h)
        above = divide(back, width)
        if not flank or not above:
            continue
        length = above[0] + h
        if not rest:
            continue
        pack = branches(rest, length, rng)
        if not pack:
            continue
        left = rng.choice([True, False])
        port = (0, h) if left else (length - h, length)
        inner = chamber(length, *pack, rng.choice((2450, 2800, 3100)), 0, port, rng, key)
        if not inner:
            continue
        base = inner.height if left else flank[0]
        p = Block(width + flank[0] + inner.height, length, hall.node)
        p.put(hall.id, base, 0, width, h)
        p.suite(back, base, h, above, hall.node)
        p.suite(side, base + width if left else 0, 0, flank, hall.node, vertical=True)
        p.place(inner, 0 if left else base + width, 0, 1 if left else 3)
        p.names[key] = "诊区内廊"
        score = penalty(p, hall, members)
        n = sum(r.kind == "consultation" for r in back + side)
        p.note = inner.note | dict(
            score=score,
            direct=n,
            elbow="west" if left else "east",
            width=p.width,
            height=length,
            sides=[len(side), len(back)],
        )
        family = (left, n, tuple(bool(x) for x in p.note["arms"]))
        if family not in best or best[family].note["score"] > score:
            best[family] = p
        if len(best) >= 8:
            break
    return sorted(best.values(), key=lambda p: p.note["score"])
