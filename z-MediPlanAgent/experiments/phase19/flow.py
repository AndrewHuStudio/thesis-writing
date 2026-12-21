"""Reduce return trips without changing access ownership, dimensions or direct chains."""

from collections import Counter
from itertools import pairwise
from layout_engine.packing import chains


def demand(project, part):
    local = set(part["boxes"])
    edges = Counter()
    for t in project["trips"]:
        if t["role"] in ("staff", "waste", "logistics"):
            continue
        for a, b in pairwise(t["stops"]):
            x, y = (k if k in local else None for k in (a, b))
            if x != y:
                edges[x, y] += 1
    return edges


def orient(project, part, direct):
    """Move whole contact chains within each face. Stop at a strict local minimum."""
    boxes = part["boxes"]
    owners = part["owners"]
    edges = demand(project, part)
    centers = {k: (r[0] + r[2]) / 2 for k, r in boxes.items()}
    centers[None] = 0
    bands = {}
    for k, h in owners.items():
        bands.setdefault((h, boxes[k][1]), []).append(k)
    for (hub, _), ids in bands.items():
        ids.sort(key=lambda x: boxes[x][0])
        runs = chains(ids, [(a, b) for a, b in direct if a in ids])
        x = boxes[ids[0]][0]
        widths = {k: boxes[k][2] - boxes[k][0] for k in ids}
        rect = boxes[hub]

        def score(parts):
            u = x
            spans = {}
            for row in parts:
                for k in row:
                    v = u + widths[k]
                    overlap = min(v, rect[2]) - max(u, rect[0])
                    minimum = (
                        2.5 if project["rooms"][k]["kind"] in {"pharmacy_counter", "registration"} else 2.2
                    )
                    if overlap < minimum - 1e-6:
                        return float("inf"), {}
                    spans[k] = (round(u, 3), round(v, 3))
                    u = v
            coords = centers | {k: (a + b) / 2 for k, (a, b) in spans.items()}
            return round(sum(n * abs(coords[a] - coords[b]) for (a, b), n in edges.items()), 4), spans

        best, walls = score(runs)
        for _ in range(len(runs) + 1):
            update = None
            for i, row in enumerate(runs):
                for j in range(i, len(runs)):
                    attempt = runs.copy()
                    if i == j:
                        if len(row) == 1:
                            continue
                        attempt[i] = row[::-1]
                    else:
                        attempt[i], attempt[j] = attempt[j], attempt[i]
                    cost, span = score(attempt)
                    if cost < best:
                        best, walls, update = cost, span, attempt
            if update is None:
                break
            runs = update
        for k, (a, b) in walls.items():
            boxes[k][0], boxes[k][2] = a, b
            centers[k] = (a + b) / 2
    return part
