"""Placement limits and the footprint of a generated single-zone plan, in metres."""

from shapely.geometry import Polygon
from shapely.ops import unary_union

from domain.floor_draft import site_areas, valid_ring
from domain.inputs import DesignError


def placement(site):
    land, setback, fixed = site.get("redline"), site.get("setback"), site.get("boundary")
    areas = site_areas(land, setback)
    if fixed and (setback or land):
        world = site.get("fixed_world", fixed)
        if world is None or not valid_ring(setback or land).covers(valid_ring(world)):
            raise DesignError("已有固定轮廓须位于当前试排范围内，请核对坐标与边界。")
    role = "fixed" if fixed else "setback" if setback else "redline" if land else None
    return fixed or setback or land, dict(role=role, setback_verified=bool(setback), **areas)


def footprint(rooms, corridor):
    occupied = unary_union([Polygon(ring) for ring in [*rooms.values(), corridor] if len(ring) >= 3])
    polygons = [occupied] if occupied.geom_type == "Polygon" else list(occupied.geoms)
    return {"area_m2": round(occupied.area, 4), "source": "generated_rooms_and_circulation",
            "polygons": [{"exterior": list(p.exterior.coords), "holes": [list(h.coords) for h in p.interiors]}
                         for p in polygons if not p.is_empty]}
