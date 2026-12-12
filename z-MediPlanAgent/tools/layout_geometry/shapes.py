"""Measure the actual polygons and compare their boundaries in metres."""

from dataclasses import dataclass
from math import dist, isfinite
from itertools import pairwise

from shapely import Polygon, STRtree, is_valid_reason, union_all
from shapely.errors import GEOSException
from shapely.geometry import mapping


LENGTH_EPS_M = 1e-6
AREA_EPS_M2 = 1e-6


def finding(code, object_ids, criterion, *, values=None, geometry=None, source=None, severity="error"):
    result = {"code": code, "severity": severity, "object_ids": list(object_ids),
              "criterion": criterion, "measurements": values or {}}
    if geometry is not None and not geometry.is_empty:
        result["geometry"] = mapping(geometry)
    if source is not None:
        result["source"] = source
    return result


def polygon(row, identifier, issues):
    points = [row["exterior"], *row["holes"]]
    try:
        shape = Polygon(points[0], holes=points[1:])
        if shape.is_valid and isfinite(shape.area) and shape.area > AREA_EPS_M2:
            return shape
        reason = is_valid_reason(shape) if not shape.is_valid else "Polygon area is degenerate"
    except (OverflowError, ValueError, GEOSException) as error:
        reason = str(error)
    issues.append(finding("invalid_polygon", [identifier], "Valid, non-degenerate polygon",
                          values={"reason": reason, "vertices": points}))
    return None


def dimensions(shape):
    rectangle = shape.minimum_rotated_rectangle
    edges = [dist(a, b) for a, b in pairwise(rectangle.exterior.coords)]
    return {"area_m2": shape.area, "perimeter_m": shape.length, "bounds_m": list(shape.bounds),
            "enclosing_short_m": min(edges), "enclosing_long_m": max(edges),
            "label_point_m": list(shape.representative_point().coords[0])}


@dataclass
class PlanGeometry:
    site: object
    buildable: object
    spaces: dict
    footprint: object
    contacts: dict
    overlaps: set
    complete: bool


def containment(shape, envelope, identifier, code, source, issues):
    if envelope is not None and not envelope.covers(shape):
        outside = shape.difference(envelope)
        if not outside.is_empty:
            issues.append(finding(code, [identifier], "The entire polygon lies in the permitted area",
                                  values={"outside_area_m2": outside.area}, geometry=outside, source=source))


def compare_spaces(spaces, issues):
    identifiers, shapes = list(spaces), list(spaces.values())
    pairs = STRtree(shapes).query(shapes, predicate="intersects")
    contacts, overlaps = {}, set()
    for left, right in sorted(zip(*pairs)):
        if left >= right:
            continue
        a, b = shapes[left], shapes[right]
        ids = identifiers[left], identifiers[right]
        key = frozenset(ids)
        overlap = a.intersection(b)
        if overlap.area > 0:
            overlaps.add(key)
            if overlap.area > AREA_EPS_M2:
                issues.append(finding("space_overlap", ids, "Interior overlap area at most the area tolerance",
                                      values={"overlap_area_m2": overlap.area, "tolerance_m2": AREA_EPS_M2},
                                      geometry=overlap))
            continue
        shared = a.boundary.intersection(b.boundary)
        if shared.length > LENGTH_EPS_M:
            contacts[key] = shared
    return contacts, overlaps


def measure_geometry(layout, issues):
    site = layout["site"]
    boundary = polygon(site["boundary"]["polygon"], "site.boundary", issues)
    buildable = []
    for index, row in enumerate(site["buildable_areas"]):
        identifier = f"site.buildable_areas[{index}]"
        if (shape := polygon(row["polygon"], identifier, issues)) is not None:
            buildable.append(shape)
            containment(shape, boundary, identifier, "buildable_outside_site", row["origin"], issues)
    envelope = union_all(buildable) if len(buildable) == len(site["buildable_areas"]) else None
    spaces = {}
    for row in layout["spaces"]:
        identifier = row["id"]
        if (shape := polygon(row["polygon"], identifier, issues)) is not None:
            spaces[identifier] = shape
            containment(shape, boundary, identifier, "space_outside_site", site["boundary"]["origin"], issues)
            containment(shape, envelope, identifier, "space_outside_buildable",
                        [area["origin"] for area in site["buildable_areas"]], issues)
    contacts, overlaps = compare_spaces(spaces, issues)
    complete = len(spaces) == len(layout["spaces"])
    footprint = union_all(tuple(spaces.values())) if complete else None
    return PlanGeometry(boundary, envelope, spaces, footprint, contacts, overlaps, complete)
