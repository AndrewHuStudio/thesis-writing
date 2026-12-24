"""Contain variable axis rectangles in a metric polygon. CP coordinates are decimetres."""

from itertools import pairwise
from math import floor, hypot
from shapely import constrained_delaunay_triangles, get_parts
from shapely.geometry.polygon import orient

from .packing import Conflict


def planes(shape, extra=()):
    """Integer supporting directions. Recompute support after rounding normals."""
    pts = list(orient(shape).exterior.coords)
    normals = set(extra)
    for (x, y), (u, v) in pairwise(pts):
        scale = 100000 / hypot(u - x, v - y)
        normals.add((round((v - y) * scale), round((x - u) * scale)))
    for a, b in sorted(normals):
        support = max(10 * (a * x + b * y) for x, y in pts)
        yield a, b, support


class Parcel:
    """Hull containment + SAT exclusion of every non-buildable triangle, including holes."""

    def __init__(self, polygon, clearance=0.18):
        if polygon.is_empty or not polygon.is_valid:
            raise Conflict("invalid parcel")
        hull = polygon.convex_hull
        self.hull = list(planes(hull))
        axes = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        self.voids = [
            list(planes(t, axes)) for t in get_parts(constrained_delaunay_triangles(hull.difference(polygon)))
        ]
        self.pad = 10 * clearance

    def contain(self, model, rect, origin=(0, 0)):
        x, y, u, v = [z + origin[i % 2] for i, z in enumerate(rect)]
        for a, b, c in self.hull:
            bound = floor(c - self.pad * (abs(a) + abs(b)) + 1e-6)
            model.add(a * (u if a > 0 else x) + b * (v if b > 0 else y) <= bound)
        for triangle in self.voids:
            sides = []
            for a, b, c in triangle:
                bound = -floor(-c - self.pad * (abs(a) + abs(b)) + 1e-6)
                side = model.new_bool_var("")
                model.add(a * (x if a > 0 else u) + b * (y if b > 0 else v) >= bound).only_enforce_if(side)
                sides.append(side)
            model.add_bool_or(sides)
