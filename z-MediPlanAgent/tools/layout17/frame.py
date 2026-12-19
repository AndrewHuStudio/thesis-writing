"""A metric local drawing basis derived from the actual buildable outline."""

from copy import deepcopy
from itertools import pairwise
from math import atan2, cos, degrees, dist, radians, sin

from shapely.affinity import rotate

from tools.layout10.location import domain


def transform(site, project, angle, centre):
    x, y = centre
    a, b = cos(radians(angle)), sin(radians(angle))

    def xy(pt):
        u, v = pt
        return [x + (u - x) * a - (v - y) * b, y + (v - y) * a + (u - x) * b]

    for item in [site["boundary"], *site["buildable_areas"], *project.get("fixed_objects", [])]:
        poly = item["polygon"]
        poly["exterior"] = list(map(xy, poly["exterior"]))
        poly["holes"] = [list(map(xy, h)) for h in poly.get("holes", [])]
    for t in site["entrance_anchors"] + site.get("optional_anchors", []):
        t["point"] = xy(t["point"])


def orient(c):
    project = c["project"]
    site = project["layout_site"]
    land = domain(project)
    box = land.minimum_rotated_rectangle
    axes = list(pairwise(list(box.exterior.coords)))
    p, q = max(axes, key=lambda ab: dist(*ab))
    az = (degrees(atan2(q[1] - p[1], q[0] - p[0])) + 45) % 90 - 45
    if abs(az) < 2 or land.envelope.area / box.area < 1.075:
        return c
    origin = list(land.centroid.coords[0])
    c = deepcopy(c)
    site = c["project"]["layout_site"]
    transform(site, c["project"], -az, origin)
    site["frame"] = "local metric"
    c["basis"] = {"origin": origin, "ccw_deg": az}
    return c


def world(geom, c):
    basis = c.get("basis")
    return rotate(geom, basis["ccw_deg"], origin=basis["origin"]) if basis else geom
