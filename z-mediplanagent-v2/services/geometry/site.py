"""Validate source rings in exact decimal units. Never rewrite the signed JSON."""
from fractions import Fraction

from .geometry import contains, inside, simple
from infrastructure.data import require


def point(pair):
    require(type(pair) is list and len(pair) == 2
            and all(type(n) in (float, int) and abs(n) <= 1e9 for n in pair), "invalid_point")
    return tuple(Fraction(str(n)) for n in pair)


def ring(points):
    require(type(points) is list and 3 <= len(points) <= 257, "invalid_ring")
    coords = tuple(point(p) for p in points)
    if coords[-1] == coords[0]:
        coords = coords[:-1]
    require(3 <= len(coords) <= 256, "invalid_ring")
    require(len(set(coords)) == len(coords), "repeated_point")
    require(simple(coords), "invalid_ring")
    return coords


def check_boundaries(site):
    boundary = ring(site["redline"])
    buildable = ring(site["buildable"])
    require(contains(boundary, buildable), "outside_redline")
    entrances = site["entrances"]
    require(type(entrances) is list and entrances, "entrances_required")
    seen = set()
    for item in entrances:
        require(type(item) is dict and set(item) == {"id", "role", "point"} and
                all(type(item[k]) is str and item[k].strip() for k in ("id", "role"))
                and item["id"] not in seen, "invalid_entrance")
        seen.add(item["id"])
        require(inside(boundary, point(item["point"])), "entrance_outside")
