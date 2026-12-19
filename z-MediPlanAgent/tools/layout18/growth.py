"""Ranking attachment alternatives using site, destination and service relationships."""

from dataclasses import asdict
from math import dist, log1p
from random import Random

from tools.layout17.grow import State, expand, extents, orders, prune, spine, topology
from tools.layout17.site import Field
from tools.layout17.tiles import seed_pose


def quality(poses, pods, links):
    anchors = {p.key: p.pt(pods[p.key].length / 2, 0) for p in poses}
    return sum(
        weight * dist(anchors[a], anchors[b]) for a, b, weight in links if a in anchors and b in anchors
    )


def doors(field, poses, pods):
    for gate in field.other:
        for p in poses:
            if p.key in gate.get("groups", []):
                yield p.pt(pods[p.key].length / 2, 0), gate["point"]
            if (gate["role"], p.key) in {
                ("emergency", "west"),
                ("ambulance", "west"),
                ("inpatient", "east"),
            }:
                area = "urgent:door" if p.key == "west" else "transfer:door"
                for r in pods[p.key].rows:
                    if r["id"] == area:
                        x, y, u, v = r["box"]
                        yield p.pt((x + u) / 2, v), gate["point"]


def growth(c, g, pods, pitch, seed, budget, forces, informed):
    field = Field(c["project"])
    primary = field.main["point"]
    distances = [
        abs(primary[1] - field.y),
        abs(primary[0] - field.x - field.span[0]),
        abs(primary[1] - field.y - field.span[1]),
        abs(primary[0] - field.x),
    ]
    facing = sorted(range(4), key=distances.__getitem__)
    x, y, u, _ = next(r["box"] for r in pods["entry"].rows if r["id"] == "windlock")
    rng = Random(seed)
    cache = {}
    plans = []
    for i in range(budget):
        j = seed + i
        opts = (
            rng.uniform(-21, 12),
            rng.uniform(0.22, 1.08),
            rng.uniform(-0.12, 1.6),
            rng.uniform(-8, 8),
            i % 3 != 0,
            rng.uniform(-14, 20),
            rng.choice([8.4, 10.8, 12.6]) if i % 4 == 1 else 0.0,
            rng.uniform(55, 145),
        )
        turn = facing[0 if i % 4 < 2 else (i // 4 + i % 4 - 1) % 3 + 1]
        start = seed_pose(turn)
        mask = field.start(start.pt((x + u) / 2, y), turn, primary)
        field.cache = cache.setdefault(turn, {})
        initial = start.boxes(pods["entry"])
        free = field.feasible(mask, initial)
        if not free:
            continue
        beam = [State([start], initial, free, 0, 0, 0, 0, 0, 0, 0)]
        order = orders(g, j)
        for key in order:
            link = g["parts"][key] + "/Z14"
            priority = 0.46 + 0.54 * (key in g["clinical"]) + 0.15 * log1p(g["links"].get(link, 0))
            ready = []
            for state in beam:
                for child in expand(state, key, pods, field, g, opts, priority):
                    if informed:
                        child.score += 0.13 * child.open_area + 1.3 * max(0, spine(child.poses, pods) - 40)
                        child.score += 0.64 * field.prices[(child.free & -child.free).bit_length() - 1]
                    if forces:
                        child.score += 0.85 * quality(child.poses, pods, forces)
                    ready.append(child)
            beam = prune(ready, 14)
            if not beam:
                break
        for t in beam:
            location = field.translate(t.free, t.boxes, list(doors(field, t.poses, pods)))
            if not location:
                continue
            price, dx, dy = location
            a, b, d, e = extents(t.boxes)
            width = max(d - a, e - b)
            run = spine(t.poses, pods)
            gap = quality(t.poses, pods, forces)
            price0 = (
                0.48 * t.loss
                + 0.6 * price
                + 0.10 * t.open_area
                + 0.006 * (d - a) * (e - b)
                - 0.19 * t.joins
                + 0.6 * width
                + 2.3 * max(0, run - 42)
                + 0.05 * t.open_area
            )
            if informed:
                # Discourage a winding approach even if the nearest door is close in plan.
                gate = (primary[0] - dx, primary[1] - dy)
                landing = start.pt((x + u) / 2, y)
                blocked = False
                for step in range(1, 21):
                    px, py = [a1 + (a2 - a1) * step / 21 for a1, a2 in zip(landing, gate)]
                    if any(x1 < px < u1 and y1 < py < v1 for x1, y1, u1, v1 in t.boxes[1:]):
                        blocked = True
                        break
                price0 += 2 * price + 0.14 * t.open_area + 1.6 * max(0, run - 42)
                price0 += 85 * blocked + 3 * max(0, dist(gate, landing) - 30)
                price0 += 1.6 * sum(p.distance for p in t.poses if p.key in g["clinical"])
                low, _, high = g["prior"]["box_fill"]
                fill = sum((u1 - x1) * (v1 - y1) for x1, y1, u1, v1 in t.boxes) / ((d - a) * (e - b))
                price0 += 70 * max(0, low - fill, fill - high)
            plans.append(
                dict(
                    score=round(price0 + 0.85 * gap, 5),
                    seed=j,
                    order=order,
                    signature=topology(t.poses, t.boxes),
                    poses=[asdict(p) for p in t.poses],
                    pitch=pitch,
                    turn=turn,
                    dx=dx,
                    dy=dy,
                    options=opts,
                    spine=run,
                    bounds=[a, b, d, e],
                    turns=t.turns,
                    branch=t.branch,
                    passage=t.open_area,
                    relation_distance=round(gap, 3),
                    access_cost=round(price, 2),
                    gardens=sum(bool(p.garden) for p in t.poses),
                    moves=t.free.bit_count(),
                )
            )
    if informed:
        for p in plans:
            p["score"] += projected_faces(p, pods, g)
    return sorted(plans, key=lambda p: p["score"])


def projected_faces(item, pods, g):
    """Estimate blocked service ends and blocked clinical facades before exact issuing."""
    from tools.layout17.tiles import Pose

    poses = [Pose(**p) for p in item["poses"]]
    blocked, visible = [], 0
    for p in poses:
        if p.key not in g["clinical"]:
            continue
        unit = pods[p.key]
        other = [box for q in poses if q.key != p.key for box in q.boxes(pods[q.key])]

        def open_side(a, b, lo, hi, pose=p, obstacles=other):
            x, y, u, v = pose.rect(a, lo, b, hi)
            return not any(min(u, i) > max(x, c) and min(v, j) > max(y, d) for c, d, i, j in obstacles)

        rail = next(r["box"] for r in unit.rows if r["id"] == p.key + ":rail")
        sides = [(-5, 0), (unit.length, unit.length + 5)]
        if not any(open_side(a, b, rail[1], rail[3]) for a, b in sides):
            blocked.append(p.key)
        visible += max(
            sum(open_side(a, b, t + 0.3, t + 3.3) for t in range(0, int(rail[1]) - 3, 4)) for a, b in sides
        )
    item["projected"] = {"blocked_ends": blocked, "open_bays": visible}
    return 43 * len(blocked) - 5 * visible
