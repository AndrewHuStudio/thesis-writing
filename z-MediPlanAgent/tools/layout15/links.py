"""Orient staff corridors in response to the two adjacent clinical depths."""

from itertools import pairwise, product
from math import dist

import networkx as nx
import shapely as sh

from tools.layout10.walls import network
from tools.layout14.city import move


def prefer_connected(parts, w):
    # For each side of the street, maximize continuous pairs of protected rear rails.
    choice = {}
    for sign in (1, -1):
        cells = sorted((i, rows) for i, s, rows, pins in parts if s == sign)
        if not cells:
            continue
        links = []
        for (a, west), (b, east) in pairwise(cells):

            def top(items, sign=sign):
                _, y, _, v = next(r["box"] for r in items if r["id"].endswith(":rail"))
                return y if sign == 1 else -v

            links.append((b - a, top(west) - top(east)))

        def score(seq, links=links):
            length = 0
            count = 0
            for (gap, difference), p, q in zip(links, seq, seq[1:]):
                joined = gap == 1 and (
                    abs(difference) <= 0.99
                    or (difference >= 1.71 and not p)
                    or (difference <= -1.71 and q)
                    or (not p and q)
                )
                length = length + 1 if joined else 0
                count += length
            return count, -sum(seq)

        # A break separates independent chains; very large runs use an outward orientation.
        best = (
            max(product([False, True], repeat=len(cells)), key=score)
            if len(cells) <= 14
            else [i <= 0 for i, _ in cells]
        )
        choice.update({(i, sign): flip for (i, _), flip in zip(cells, best)})
    for i, sign, items, pins in parts:
        if choice[i, sign]:
            items, pins = move(items, pins, (2 * i + 1) * w, 0, turn=2, flip=True)
        yield items, pins


def approaches(rooms, anchors):
    """Suggest exposed working entrances without altering a fixed choice or point."""
    lookup = {r["id"]: r for r in rooms}
    back = {k for k, r in lookup.items() if r["kind"] == "corridor" and r.get("zone") == "back"}
    graph = nx.Graph()
    graph.add_nodes_from(back)
    faces = []
    shell = sh.union_all([sh.box(*r["box"]) for r in rooms])
    if shell.geom_type != "Polygon":
        return
    for wall in network(rooms):
        ids = wall["spaces"]
        if not set(ids) <= back:
            continue
        if len(ids) == 2 and wall["length"] >= 1.7:
            graph.add_edge(*ids)
        if len(ids) == 1 and wall["length"] >= 2.65 and shell.exterior.covers(sh.LineString(wall["axis"])):
            faces.append((ids[0], sh.LineString(wall["axis"]).centroid.coords[0], wall["normal"]))
    count = {k: sum(t.endswith(":rail") for t in nx.node_connected_component(graph, k)) for k in back}
    reserved = {a.get("first") for a in anchors}
    for a in sorted(anchors, key=lambda a: {"staff": 0, "waste": 1, "logistics": 2}.get(a["role"], 3)):
        if a["role"] not in {"staff", "logistics", "waste"} or a.get("first"):
            continue

        def cost(option, a=a):
            key, pt, normal = option
            behind = sum((x - y) * n for x, y, n in zip(a["point"], pt, normal))
            return dist(a["point"], pt) + max(0, behind) * 1.6 - 30 * count[key]

        options = [face for face in faces if face[0] not in reserved]
        if options:
            a["first"] = min(options, key=cost)[0]
            reserved.add(a["first"])
