"""Pack connected components onto faces of an ordered path of access spaces.

The DP retains distinct width bounds so a large room cannot be resized away
to balance a row. Coordinates here are decimetres until materialisation.
"""

from math import ceil, floor
import networkx as nx


class Conflict(ValueError):
    def __init__(self, code, *objects):
        self.code, self.objects = code, list(objects)
        super().__init__(f"{code}: {', '.join(map(str, objects))}")


def chains(members, direct):
    graph = nx.Graph()
    graph.add_nodes_from(members)
    for a, b in direct:
        if a in members or b in members:
            if a not in members or b not in members or a == b:
                raise Conflict("direct requires same hub", a, b)
            graph.add_edge(a, b)
    groups = []
    for component in nx.connected_components(graph):
        sub = graph.subgraph(component)
        ends = [n for n in members if n in component and sub.degree(n) <= 1]
        if len(component) == 1:
            groups.append(ends)
        elif len(ends) != 2 or len(sub.edges) != len(component) - 1:
            raise Conflict(
                "direct must be a path, not a cycle or branch. Remove excess doors; shared hub already provides access",
                *sorted(component),
            )
        else:
            groups.append(nx.shortest_path(sub, *ends))
    return groups


def bounds(room, depth):
    d = (depth - 2) / 10
    if d + 1e-8 < room["short"]:
        return None
    # Include an allowance for possible column corners, checked again on actual coordinates.
    lo = ceil(10 * max(room["short"], (room["area"] + 0.16) / d, d / 2.35) - 1e-8) + 2
    hi = floor(10 * min(room["cap"] / d, d * 2.35) + 1e-8) + 2
    return (lo, hi) if lo <= hi else None


def split(parts, sizes, limit, minimum, maximum, single):
    states = {(0, 0): (0, 0, (), ())}
    for part in parts:
        options = []
        for i in range(1 if single else 2):
            if all(sizes[i][k] for k in part):
                options.append((i, *[sum(sizes[i][k][j] for k in part) for j in range(2)]))
        next_states = {}
        for (x, y), (mx, my, a, b) in states.items():
            for side, lo, hi in options:
                pos = (x, y + lo) if side else (x + lo, y)
                if max(pos) > limit:
                    continue
                value = (mx, my + hi, a, b + tuple(part)) if side else (mx + hi, my, a + tuple(part), b)
                before = next_states.get(pos)
                if not before or min(value[:2]) > min(before[:2]):
                    next_states[pos] = value
        # Only the best balanced width pairs survive very large components.
        if len(next_states) > 120:
            keep = sorted(next_states, key=lambda p: (max(p), sum(p)))[:120]
            next_states = {p: next_states[p] for p in keep}
        states = next_states
    choices = []
    for (x, y), (mx, my, a, b) in states.items():
        length = max(x, y, minimum)
        cap = min(mx, maximum, limit, my if not single else limit)
        if length <= cap:
            choices.append((length, abs(x - y), -cap, a, b))
    if not choices:
        return None
    length, _, negative, a, b = min(choices)
    return length, -negative, (a, b)


def distribute(total, ranges):
    # Water-fill short fronts first, respecting each room's aspect and area limits.
    result = [lo for lo, _ in ranges]
    for _ in range(total - sum(result)):
        available = (i for i, v in enumerate(result) if v < ranges[i][1])
        i = min(available, key=lambda j: result[j] / ranges[j][0])
        result[i] += 1
    return result


def materialize(rows, sizes, depths, path, hubs, width):
    boxes, owners, x = {}, {}, 0
    lengths = distribute(width, [r[:2] for r in rows])
    for (lo, hi, bands), hub, length in zip(rows, hubs, lengths):
        key = hub["name"]
        boxes[key] = [x, depths[0], x + length, depths[0] + path]
        for i, band in enumerate(bands):
            if not band:
                continue
            widths = distribute(length, [sizes[i][k] for k in band])
            u, y = x, (depths[0] + path if i else 0)
            for k, w in zip(band, widths):
                boxes[k] = [u, y, u + w, y + depths[i]]
                owners[k] = key
                u += w
        x += length
    return dict(
        width=x / 10,
        height=(sum(depths) + path) / 10,
        owners=owners,
        boxes={k: [n / 10 for n in rect] for k, rect in boxes.items()},
    )


def pack(rooms, group, direct, max_length, *, target=None, depth_hint=4.8, compact=0):
    """Solve a group in its own coordinate frame. A local revision fixes its envelope."""
    hubs = group["hubs"]
    clusters = [chains(h["rooms"], direct) for h in hubs]
    members = [k for h in hubs for k in h["rooms"]]
    limit = floor(max_length * 10 + 1e-6)
    space = [rooms.get(h["name"]) for h in hubs]
    depth_set = sorted({32, 36, 39, 42, 45, 48, 51, 54, 57, 60, 63, round(depth_hint * 10)})
    table = {d: {k: bounds(rooms[k], d) for k in members} for d in depth_set}
    best, solution = float("inf"), None
    for d1 in depth_set:
        for d2 in [*depth_set, 0]:
            if d2 and len(members) < 2:
                continue
            if not d2 and len(members) > 7:
                continue
            sizes = table[d1], table.get(d2)
            if any(not sizes[0][k] and (not d2 or not sizes[1][k]) for k in members):
                continue
            paths = (
                [round(target[1] * 10) - d1 - d2]
                if target
                else [30, 33, 36, 39, 42, 45, 48, 51, 54, 57, 60, 63, 66]
            )
            cache = {}
            for path in paths:
                if path < 30 or path > 66:
                    continue
                rows = []
                for index, (hub, room, parts) in enumerate(zip(hubs, space, clusters)):
                    area = hub.get("area", 0)
                    rng = bounds(room, path) if room else (max(29, ceil(100 * area / path)), limit)
                    if not rng:
                        break
                    if rng[0] > limit:
                        break
                    key = index, rng
                    if key not in cache:
                        cache[key] = split(parts, sizes, limit, *rng, d2 == 0)
                    row = cache[key]
                    if not row:
                        break
                    rows.append(row)
                if len(rows) != len(hubs):
                    continue
                width = sum(r[0] for r in rows)
                if target:
                    lock = round(target[0] * 10)
                    if not width <= lock <= sum(r[1] for r in rows):
                        continue
                    width = lock
                if width > limit:
                    continue
                height = d1 + d2 + path
                cost = width * height / 100 + (0 if d2 else 20) + abs(d1 - depth_hint * 10) * 0.4
                cost += (abs(d2 - depth_hint * 10) * 0.4 if d2 else 0) + compact * width / 10
                if cost < best:
                    best = cost
                    solution = rows, sizes, (d1, d2), path, hubs, width
    if len(hubs) > 1 or target or not solution:
        from .contact import offset_faces

        alternative = offset_faces(rooms, group, clusters, limit, target, depth_hint, compact, bounds)
        if alternative:
            cost = alternative["width"] * (alternative["height"] + compact)
            if not solution or cost < best - 1:
                return alternative
    if solution is None:
        raise Conflict("no partition within area, short-side and frontage bounds", group["name"], *members)
    result = materialize(*solution)
    result["hubs"] = [h["name"] for h in hubs]
    result["group"] = group["name"]
    return result


def widths(room, depth):
    area = room["area"]
    net = (depth - 2) / 10
    # Net after wall faces and an allowance for posts. Verify exact intersections separately.
    low = max(room["short"], (area * 1.007 + 0.33) / net)
    lo = ceil(low * 10) + 2
    hi = floor(room["cap"] * 10 / net) + 2
    if net < room["short"] or hi < lo:
        return None
    return lo, hi


def rotate(r, turn):
    x, y, u, v = r
    return [(x, y, u, v), (-v, x, -y, u), (-u, -v, -x, -y), (y, -u, v, -x)][turn]
