from math import dist

import networkx as nx
from shapely.geometry import LineString, Polygon

from domain.geometry import EPS


def as_shapes(layout):
    shapes = {room_id: Polygon(ring) for room_id, ring in layout["rooms"].items()}
    return shapes | {"@corridor": Polygon(layout["corridor"])}


def route_graph(shapes, layout):
    graph = nx.Graph()
    positions = {}
    walkable_corridor = shapes["@corridor"].buffer(EPS)

    def connect(left, right):
        graph.add_edge(left, right, weight=dist(positions[left], positions[right]))

    positions["@entry"] = tuple(layout["entry"])
    graph.add_node("@entry")
    previous = "@entry"
    spine_ids = []
    for index, position in enumerate(layout["centerline"]):
        node = f"@spine:{index}"
        positions[node] = tuple(position)
        spine_ids.append(node)
        if walkable_corridor.covers(LineString([positions[previous], positions[node]])):
            connect(previous, node)
        previous = node
    for room_id, shape in shapes.items():
        if room_id != "@corridor":
            positions[room_id] = (shape.centroid.x, shape.centroid.y)
            graph.add_node(room_id)
    for index, door in enumerate(layout["doors"]):
        node = f"@door:{index}"
        midpoint = LineString(door["line"]).interpolate(0.5, normalized=True)
        positions[node] = (midpoint.x, midpoint.y)
        for space_id in door["pair"]:
            if space_id != "@corridor":
                connect(space_id, node)
            else:
                candidates = sorted(spine_ids, key=lambda spine_id: dist(positions[spine_id], positions[node]))
                for spine_id in candidates:
                    link = LineString([positions[node], positions[spine_id]])
                    if walkable_corridor.covers(link):
                        connect(node, spine_id)
                        break
    return graph, positions
