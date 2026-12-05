"""Measured envelopes and explicitly provisional floor capacity for concept design."""
from domain.floor_draft import fingerprint, site_areas, valid_ring


def site_context(state):
    floor = state.get("floor") or {}
    site = floor.get("site") or {}
    land = state.get("site_redline") or (site.get("redline") or {}).get("ring_m")
    setback = state.get("building_setback") or (site.get("setback") or {}).get("ring_m")
    footprint = state.get("building_footprint") or (site.get("footprint") or {}).get("ring_m")
    if not any((land, setback, footprint)):
        return {}
    result = site_areas(land, setback)
    result.update(footprint_m2=round(valid_ring(footprint).area, 2) if footprint else None,
                  floor_budget_m2=(floor.get("budget") or {}).get("total_m2"),
                  geometry_version=fingerprint([land, setback, footprint]))
    if setback:
        polygon = valid_ring(setback)
        box = polygon.minimum_rotated_rectangle
        vertices = list(box.exterior.coords)
        from math import dist
        spans = sorted(round(dist(vertices[i], vertices[i + 1]), 2) for i in (0, 1))
        result.update(setback_span_m=spans, setback_box_fill=round(polygon.area / box.area, 3))
    return result
