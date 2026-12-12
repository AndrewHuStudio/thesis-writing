"""Geometric use and design comparisons for Layout 02C candidates."""

from collections import defaultdict
from itertools import combinations

from shapely import Polygon, box, union_all

from experiments.layout_scale_metrics import design_metrics, displacement, parts, shape


NON_ROOM_TYPES = {"entrance", "corridor", "hall"}


def furniture_witness(polygon, size=(2.4, 3.0)):
    """Check a declared test footprint in its two orthogonal orientations."""
    west, south, east, north = polygon.bounds
    for width, depth in (size, size[::-1]):
        if east - west + 1e-6 < width or north - south + 1e-6 < depth:
            continue
        for xf in (0, .25, .5, .75, 1):
            for yf in (0, .25, .5, .75, 1):
                x, y = west + xf * max(0, east - west - width), south + yf * max(0, north - south - depth)
                if polygon.covers(box(x, y, min(x + width, east), min(y + depth, north))):
                    return [x, y, x + width, y + depth]
    return None


def shape_quality(layout, audit):
    polygons = {row["id"]: shape(row) for row in layout["spaces"]}
    footprint = union_all(list(polygons.values()))
    envelope = union_all([shape(row) for row in layout["site"]["buildable_areas"]])
    rooms = [row for row in audit["spaces"] if row["type"] not in NON_ROOM_TYPES]
    furniture = {row["id"]: furniture_witness(polygons[row["id"]]) for row in rooms}
    circulation = [row for row in audit["spaces"] if row["type"] == "corridor"]
    gaps = [Polygon(ring) for component in parts(footprint) for ring in component.interiors]
    footprints = design_metrics(layout, audit, [row["id"] for row in circulation])
    indoor_links = defaultdict(set)
    counterparts = defaultdict(set)
    for opening in audit["openings"]:
        start, end = opening["from_id"], opening["to_id"]
        if opening["status"] != "valid" or end is None:
            continue
        (x1, y1), (x2, y2) = opening["segment_m"]
        for identifier, other in ((start, end), (end, start)):
            point = polygons[identifier].representative_point()
            if abs(x1 - x2) < 1e-6:
                face = "west" if x1 < point.x else "east"
            else:
                face = "south" if y1 < point.y else "north"
            indoor_links[identifier].add(face)
            counterparts[identifier].add(other)
    footprints.update(
        room_span_m={row["id"]: row["enclosing_short_m"] for row in rooms},
        room_aspect_ratio={row["id"]: row["enclosing_long_m"] / row["enclosing_short_m"] for row in rooms},
        furniture_trial={"size_m": [2.4, 3.0], "witnesses": furniture,
                         "placed_count": sum(value is not None for value in furniture.values())},
        occupied_envelope_fraction=footprint.area / envelope.area,
        occupied_convex_hull_fraction=footprint.area / footprint.convex_hull.area,
        unoccupied_within_hull_m2=footprint.convex_hull.intersection(envelope).difference(footprint).area,
        narrow_enclosed_void_m2=sum(gap.area for gap in gaps if gap.buffer(-.75).is_empty),
        corridor_axes={row["id"]: sorted(indoor_links[row["id"]]) for row in circulation},
        max_corridor_aspect=max((row["enclosing_long_m"] / row["enclosing_short_m"] for row in circulation), default=None),
        hall_direct_interfaces={row["id"]: sorted(counterparts[row["id"]])
                                for row in audit["spaces"] if row["type"] == "hall"},
    )
    return footprints


def compare_schemes(layouts, receipts):
    comparisons = []
    for a, b in combinations(layouts, 2):
        left = receipts[a].get("contact_sides", {})
        right = receipts[b].get("contact_sides", {})
        common = left.keys() & right.keys()
        access_axes_changed = sum(left[key] // 2 != right[key] // 2 for key in common)
        comparisons.append({"a": a, "b": b, "contact_axes_changed": access_axes_changed if common else None,
                            "compared_contact_axes": len(common), **displacement(layouts[a], layouts[b])})
    return comparisons
