"""Inward clearance and triangulated paths migrated from 02H-F."""

from itertools import pairwise
from math import dist

import networkx as nx
from shapely import Point, LineString, get_parts, constrained_delaunay_triangles


def approach(poly, seg, rad=0.6):
    # For oblique faces the midpoint can differ by a few floating point ulps.
    (x, y), (u, v) = seg
    w = dist(*seg)
    for sign in (1, -1):
        pt = (
            (x + u) / 2 + sign * (v - y) * (rad + 0.002) / w,
            (y + v) / 2 + sign * (x - u) * (rad + 0.002) / w,
        )
        if poly.covers(Point(pt)) and poly.boundary.distance(Point(pt)) >= rad - 1e-6:
            if (LineString([((x + u) / 2, (y + v) / 2), pt]) - poly).length < 1e-6:
                return pt
    return None


def inset(poly, seg):
    return approach(poly, seg, 0.611) if seg else None


class Navigation:
    """One safe triangulation of the occupied-clear region, reused across portal pairs."""

    def __init__(self, poly):
        self.poly = poly
        # Offset such that even the chords at reflex corners leave a 0.6 m radius.
        self.regions = list(get_parts(poly.buffer(-0.610, quad_segs=5)))
        self.graph = None
        self.cache = {}

    def component(self, q):
        if q:
            for i, p in enumerate(self.regions):
                if p.covers(Point(q)):
                    return i
        return None

    def prepare(self):
        self.graph = nx.Graph()
        self.triangles = []
        edges = {}
        for region in self.regions:
            for t in get_parts(constrained_delaunay_triangles(region)):
                n = len(self.triangles)
                self.triangles.append(t)
                self.graph.add_node(n)
                for a, b in pairwise(t.exterior.coords):
                    edge = tuple(sorted([a, b]))
                    if edge in edges:
                        j = edges[edge]
                        self.graph.add_edge(
                            n,
                            j,
                            mid=((a[0] + b[0]) / 2, (a[1] + b[1]) / 2),
                            weight=t.centroid.distance(self.triangles[j].centroid),
                        )
                    edges[edge] = n

    def path(self, first, last):
        a, b = inset(self.poly, first), inset(self.poly, last)
        reg = self.component(a)
        if reg is None or reg != self.component(b):
            return None
        if (a, b) in self.cache:
            return self.cache[a, b]
        surface = self.regions[reg]
        result = [a]
        if not surface.covers(LineString([a, b])):
            if self.graph is None:
                self.prepare()
            u, v = [next(i for i, g in enumerate(self.triangles) if g.covers(Point(q))) for q in (a, b)]
            chain = nx.shortest_path(self.graph, u, v, weight="weight")
            mids = [self.graph[i][j]["mid"] for i, j in pairwise(chain)]
            prev = a
            for target in [*mids, b]:
                if not surface.covers(LineString([result[-1], target])):
                    result.append(prev)
                prev = target
        result.append(b)
        line = LineString(result)
        if not self.poly.covers(line) or self.poly.boundary.distance(line) < 0.60 - 1e-6:
            return None
        pts = [
            tuple(LineString(first).centroid.coords[0]),
            *result,
            tuple(LineString(last).centroid.coords[0]),
        ]
        self.cache[a, b] = pts
        return pts
