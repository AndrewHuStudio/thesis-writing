"""Trade walking distances against continuity by exchanging complete two-sided clinical bays."""

from collections import defaultdict
from math import exp


def distribute(clusters, cols, levels, slots, has_through, rng):
    spans = [0] * cols
    points = []
    for col in slots:
        spans[col] += 1
    for col in slots:
        spans[col] -= 1
        points.append((col, spans[col] + int(col == 0 and has_through)))
    weight = defaultdict(float)
    halls = defaultdict(list)
    visits = defaultdict(list)
    roles = []
    for i, c in enumerate(clusters):
        arrival = service = 0.0
        for unit in c:
            for room in unit:
                kind = room["kind"]
                if kind == "hall":
                    halls[room["group"]].append(i)
                    arrival += 1.0
                elif kind == "consultation":
                    visits[room["group"]].append(i)
                    arrival += 0.45
                elif kind in ("pharmacy_counter", "registration"):
                    arrival += 4.0
                elif kind in ("storage", "sterile_supply", "waste_handling", "staff_support"):
                    service += 0.6
        roles.append((arrival, service))
    for g, homes in halls.items():
        for h in homes:
            for i in visits[g]:
                if i != h:
                    weight[tuple(sorted((h, i)))] += 3.5 / len(homes)

    def travel(i, j):
        a, b = points[i]
        c, d = points[j]
        return abs(b - d) + 1.48 * abs(a - c)

    costs = [
        [(y + 1.2 * abs(x - (cols - 1) * 0.5)) * a + (levels - y - 1) * b for x, y in points]
        for a, b in roles
    ]
    edges = defaultdict(dict)
    for (i, j), price in weight.items():
        edges[i][j] = edges[j][i] = price
    order = list(range(len(clusters)))
    if len(order) < 2:
        return clusters
    best = order[:]
    lowest = current = 0
    steps = len(order) * 22
    for n in range(steps):
        i, j = rng.sample(range(len(order)), 2)
        a, b = order[i], order[j]
        delta = costs[i][b] + costs[j][a] - costs[i][a] - costs[j][b]
        for s, t in ((i, j), (j, i)):
            for k, price in edges[s].items():
                if k != t:
                    delta += price * (travel(order[t], order[k]) - travel(order[s], order[k]))
        if delta <= 0 or rng.random() < exp(-delta / (0.08 + 3 * (1 - n / steps))):
            order[i], order[j] = b, a
            current += delta
            if current < lowest:
                best = order[:]
                lowest = current
    result = [None] * len(order)
    for k, v in enumerate(best):
        result[v] = clusters[k]
    return result
