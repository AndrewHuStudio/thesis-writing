"""Interpret v4 access. Allocate whole service branches before routing public circulation."""

from dataclasses import dataclass
from math import dist

import networkx as nx
import shapely as sh
from shapely import box

from core.tools import ToolError
from tools.layout_embedding import formal_graph
from tools.layout_network.banks import balance_components
from tools.layout_network.program import Unsupported


@dataclass
class Branch:
    corridor: str
    gate: str | None
    leaves: list
    entries: list


def unsupported(message, *affected):
    raise ToolError("unsupported_layout_graph", message, affected_entities=list(affected))


def structure(topology, project):
    rows = {r["id"]: r for r in topology["instances"]}
    kinds = {k: r["semantics"]["type"] for k, r in rows.items()}
    graph = formal_graph(topology)
    entries = {}
    for key, kind in kinds.items():
        if kind != "entrance":
            continue
        if graph.degree(key) != 1:
            unsupported("An entrance needs one interior link", key)
        root = next(iter(graph[key]))
        foyer = None
        if kinds[root] in ("hall", "vestibule") and not rows[root]["room_id"] and graph.degree(root) == 2:
            foyer = root
            root = next(i for i in graph[foyer] if i != key)
        if kinds[root] != "corridor":
            unsupported("Need a common corridor, optionally via one unprogrammed foyer", key, root)
        entries[key] = (root, foyer)
    if not nx.is_tree(graph) or len(entries) not in (1, 2) or len({p[0] for p in entries.values()}) != 1:
        unsupported("Service wings need a tree and one public trunk with one or two entrances", *entries)
    main = next(iter(entries.values()))[0]
    entry_links = {foyer or k for k, (_, foyer) in entries.items()}
    units = {r["hall"]: set(r["serves"]) for r in project.get("waiting_units", [])}
    branches = []
    for link in sorted(set(graph[main]) - entry_links):
        gate = None
        local = link
        if kinds[link] == "hall" and graph.degree(link) == 2:
            gate = link
            local = next(i for i in graph[link] if i != main)
        if kinds[local] != "corridor" or rows[local]["room_id"]:
            unsupported(
                "Each service interface needs a local corridor, optionally through its waiting hall", link
            )
        leaves = sorted(set(graph[local]) - {gate or main})
        if not leaves or any(graph.degree(k) != 1 or not rows[k]["room_id"] for k in leaves):
            unsupported("Rooms must be terminal and connected to the local corridor", local, *leaves)
        halls = [k for k in leaves if kinds[k] == "hall"] + ([gate] if gate else [])
        clinics = {rows[k]["room_id"] for k in leaves if kinds[k] == "consultation"}
        if len(halls) != 1 or not units or units.get(halls[0]) != clinics:
            unsupported(
                "Each branch needs the matching explicit waiting service and its consultations", local, *halls
            )
        origins = {
            k
            for a in topology["entrance_assignments"]
            if rows[halls[0]]["node_id"] in a["target_node_ids"]
            for k in entries
            if rows[k]["node_id"] in a["entrance_node_ids"]
        }
        branches.append(Branch(local, gate, leaves, sorted(origins or entries)))
    if len(branches) not in (2, 3):
        unsupported("Use two or three service branches", main)
    return rows, graph, main, entries, branches


def pack(wing, rows, areas, depth):
    """Canonical coordinates, origin on the public interface. +Y points into the group."""
    spans = {}
    for key in wing.leaves:
        net = areas[rows[key]["room_id"]]
        span = round(net / depth, 3)
        if span < 1.75 or (rows[key]["semantics"]["type"] == "consultation" and (depth < 4.2 or span < 3.35)):
            unsupported("No suitable frontage at this room depth", wing.corridor, key)
        spans[key] = span
    order = sorted(spans, key=lambda k: (-spans[k], k))
    log = []
    weights = [round(spans[k] * 1000) for k in order]
    try:
        banks = balance_components(order, weights, [(sum(weights), 1)] * 2, log)
    except Unsupported as e:
        unsupported(str(e), wing.corridor)
    shapes = {}
    throat = 0
    width = 2 * depth + 3
    if wing.gate:
        area = areas[rows[wing.gate]["room_id"]]
        face = min(9, width, area / 2)
        if face < 3:
            unsupported("Waiting interface has insufficient area", wing.gate)
        throat = round(area / face, 3)
        shapes[wing.gate] = (-face / 2, 0, face / 2, throat)
    end = 0
    for sign, bank in zip((-1, 1), banks):
        cursor = throat

        def key_order(key):
            return ({"hall": 0, "consultation": 1}.get(rows[key]["semantics"]["type"], 2), key)

        for key in sorted(bank, key=key_order):
            next_y = round(cursor + spans[key], 3)
            x = sign * 1.5
            shapes[key] = (x, cursor, x + sign * depth, next_y)
            cursor = next_y
        end = max(end, cursor)
    shapes[wing.corridor] = (-1.5, throat, 1.5, end)
    return shapes, width, end, log


AXES = ((1, 0), (0, 1), (-1, 0), (0, -1))


def offset(point, direction, length):
    return tuple(round(x + t * length, 4) for x, t in zip(point, direction))


def bounds(point, d, w, l):
    a, b = offset(point, d, 1.5)
    x, y = offset((a, b), d, l)
    dx, dy = abs(d[1]) * w / 2, abs(d[0]) * w / 2
    return (min(a, x) - dx, min(b, y) - dy, max(a, x) + dx, max(b, y) + dy)


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def square(p):
    x, y = p
    return x - 1.5, y - 1.5, x + 1.5, y + 1.5


def lattice(envelope):
    a, b, c, d = envelope.bounds
    nx_, ny_ = int(c - a - 3) + 1, int(d - b - 3) + 1
    if nx_ * ny_ > 25000:
        unsupported("Service-region grid exceeds 25000 cells")
    points = [(round(a + x + 1.5, 3), round(b + y + 1.5, 3)) for x in range(nx_) for y in range(ny_)]
    if not points:
        return set()
    sh.prepare(envelope)
    valid = sh.covers(envelope, sh.box(*zip(*(square(p) for p in points))))
    return {p for p, ok in zip(points, valid) if ok}


def place_entries(anchors, entries, grid):
    taken = []
    terminals = {}
    shapes = {}
    doors = []
    for k, anchor in sorted(anchors.items()):
        foyer = entries[k][1]
        choices = []
        for p in grid:
            for direction in AXES:
                end = offset(p, direction, 3)
                dock = offset(p, direction, 6 if foyer else 3)
                if end not in grid or dock not in grid:
                    continue
                face = offset(p, direction, -1.5)
                if sum((a - f) * v for a, f, v in zip(anchor, face, direction)) >= 0:
                    continue
                if any(overlap(x, square(t)) for x in taken for t in (p, end, dock)):
                    continue
                choices.append((dist(anchor, face), p, direction, face, end, dock))
        if not choices:
            unsupported("No supported entrance strip inside buildable boundary", k)
        _, p, d, face, end, dock = min(choices)
        shapes[k] = box(*square(p))
        if foyer:
            shapes[foyer] = box(*square(end))
        taken.extend([square(p), square(end), square(dock)])
        terminals[k] = dock
        cross = (d[1], -d[0])
        doors.append(dict(from_id=k, to_id=None, segment=[list(offset(face, cross, i)) for i in (-0.6, 0.6)]))
    return shapes, terminals, doors


@dataclass
class Position:
    at: tuple
    axis: tuple
    region: tuple
    shapes: dict
    depth: float
    score: float
    allocation: list

    def geometry(self):
        dx, dy = self.axis
        a, b = offset(self.at, self.axis, 1.5)

        def world(x, y):
            return round(a + x * dy + y * dx, 3), round(b - x * dx + y * dy, 3)

        return {k: box(*world(x, y), *world(u, v)) for k, (x, y, u, v) in self.shapes.items()}


def proposals(branch, rows, areas, envelope, grid, terminals, entry_shapes, reasons):
    reserved = [g.bounds for g in entry_shapes.values()] + [square(t) for t in terminals.values()]
    scores = {}
    for depth in (5.0, 4.5):
        try:
            shapes, w, length, log = pack(branch, rows, areas, depth)
        except ToolError as exc:
            reasons.append(
                dict(group=branch.corridor, depth=depth, reason=str(exc), ids=exc.affected_entities)
            )
            continue
        for axis in AXES:
            points = sorted(grid)
            rectangles = [bounds(p, axis, w, length) for p in points]
            valid = sh.covers(envelope, sh.box(*zip(*rectangles)))
            good = []
            for p, rect, ok in zip(points, rectangles, valid):
                if not ok or any(overlap(rect, b) for b in reserved):
                    continue
                travel = min(dist(p, terminals[k]) for k in branch.entries)
                good.append(Position(p, axis, rect, shapes, depth, travel + length, log))
            reasons.append(
                dict(group=branch.corridor, depth=depth, axis=axis, extent=[w, length], slots=len(good))
            )
            # Keep near alternatives, but preserve different regions beyond a bottleneck.
            selected = []
            for opt in sorted(good, key=lambda opt: opt.score):
                if all(dist(q.at, opt.at) >= 3 for q in selected):
                    selected.append(opt)
                    if len(selected) == 32:
                        break
            scores[axis, depth] = selected
    return sorted((v for g in scores.values() for v in g), key=lambda v: v.score)
