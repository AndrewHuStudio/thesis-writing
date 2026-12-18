"""Re-cut the waiting area and the medical rooms when global frontage changes."""

from random import Random
from math import sqrt
from tools.layout08.cells import total, area, divide, chamber
from tools.layout08.clusters import options, assignment, branches, penalty
from tools.layout08.portals import capacity


def request(index, pod, widths):
    """Invert competing waiting room and flank areas against a span request.
    Repartition behind this edge, including the traffic residuals.
    """
    hall = pod.hall
    members = pod.members
    rng = Random(6021 + index)
    host = "pod" + str(index)
    best = {}
    for i in range(5000):
        sides, rest = assignment(members, rng)
        if not rest:
            continue
        target = widths[i % len(widths)]
        h = round((area(hall) + total(sides[0]) + total(sides[1])) / target) + rng.randrange(
            -500, 501, 25
        )
        if not 4550 <= h <= 8800:
            continue
        w = round(area(hall) / h)
        if abs(w * h - area(hall)) > 4999 or not 4750 <= w <= 12600:
            continue
        flanks = [divide(rows, h) if rows else (0, [0]) for rows in sides]
        if not all(flanks):
            continue
        a = flanks[0][0]
        span = a + w + flanks[1][0]
        pack = branches(rest, span, rng)
        if not pack:
            continue
        cut = chamber(span, *pack, rng.choice([2450, 2600, 2800]), h, (a, a + w), rng, host)
        if not cut:
            continue
        cut.host = hall.node
        cut.names[host] = "诊区内廊"
        cut.links.append((hall.node, host))
        cut.put(hall.id, a, 0, w, h)
        for rows, x, split in zip(sides, (0, a + w), flanks):
            cut.suite(rows, x, 0, split, hall.node, True)
        n = sum(r.kind == "consultation" for rows in sides for r in rows)
        cost = penalty(cut, hall, members)
        cut.note.update(request=target, direct=n, score=cost)
        key = span // 1250, n
        if key not in best or cost < best[key].note["score"]:
            best[key] = cut
    return list(best.values())


def pools(z, units, rear, log):
    """Send the transverse depth, span per department and opposing row lengths back to local cuts."""
    result = []
    for i, p in enumerate(z.pods):
        nominal = round(sqrt(p.area * 1.17) * 1000)
        bounds = sorted({r.width for r in rear if 12500 <= r.width <= 24000})
        widths = [nominal, round(nominal * 0.83), round(nominal * 1.13)]
        if bounds:
            widths.extend([bounds[0], bounds[-1]])
        widths += [round((p.area * 1.18e6) / r.height) for r in rear[::5]]
        local = list(options(i, p))
        core = any(r.kind == "vertical_core" for r in p.members)
        if not core:
            local += request(i, p, widths)
        testing = sorted(local, key=lambda b: b.note["score"] - 1.4 * b.note.get("direct", 0))
        seat = next(r for r in units if r["hall"] == p.hall.id)
        good = []
        seen = set()
        for b in testing:
            if b.width in seen:
                continue
            if capacity(b, p, seat) >= seat["minimum_seats"]:
                good.append(b)
                seen.add(b.width)
            if len(good) >= 14:
                break
        log[p.hall.node] = dict(
            nominal=nominal,
            requests=widths,
            tested=len(local),
            ready=len(good),
            recut=sum("request" in r.note for r in good),
        )
        result.append(good or testing[:3])
    return result
