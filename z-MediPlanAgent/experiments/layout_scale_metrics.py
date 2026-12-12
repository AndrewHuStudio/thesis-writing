"""Measure comparative schematic design indicators from generated and audited objects."""

from collections import Counter, defaultdict
from math import ceil
from statistics import mean

from shapely import Polygon, union_all


def path_statistics(audit):
    rows = defaultdict(list)
    for row in audit["circulation"]:
        rows[row["kind"]].append(row)
    result = {}
    for kind, paths in rows.items():
        lengths = sorted(row["length_m"] for row in paths if row["status"] == "realized")
        result[kind] = {"total": len(paths), "realized": len(lengths),
                        "mean_m": mean(lengths) if lengths else None,
                        "p90_m": lengths[ceil(.9 * len(lengths)) - 1] if lengths else None,
                        "max_m": lengths[-1] if lengths else None}
    return result


def shape(row):
    return Polygon(row["polygon"]["exterior"], holes=row["polygon"]["holes"])


def parts(shape):
    return [shape] if shape.geom_type == "Polygon" else list(shape.geoms)


def design_metrics(layout, audit, primary_ids):
    plans = {row["id"]: shape(row) for row in layout["spaces"]}
    footprint = union_all(list(plans.values()))
    occupied = audit["site"]["occupied_union_m2"]
    targets = [row for row in audit["spaces"] if row.get("area_deviation_m2") is not None]
    groups = defaultdict(list)
    for room in audit["spaces"]:
        groups[room["group_id"]].append(plans[room["id"]])
    by_group = {group: union_all(rooms) for group, rooms in groups.items()}
    corridor_m2 = sum(row["area_m2"] for row in audit["spaces"] if row["type"] == "corridor")
    min_door = min((row["width_m"] for row in audit["openings"] if row["status"] == "valid"), default=None)
    direct = [row for row in audit["access"] if row["kind"] == "access"]
    patient_rooms = [row for row in audit["spaces"] if row["type"] in {"consultation", "examination", "treatment"}]
    tip = [row for row in audit["issues"] if row["severity"] == "error"]
    return {"spaces": len(layout["spaces"]), "function_groups": len(groups),
            "room_polygon_count": sum(row["room_id"] is not None for row in audit["spaces"]),
            "largest_noncirculation_space_m2": max(row["area_m2"] for row in audit["spaces"]
                                                   if row["type"] != "corridor"),
            "errors": dict(Counter(row["code"] for row in tip)),
            "warnings": dict(Counter(row["code"] for row in audit["issues"] if row["severity"] == "warning")),
            "outside_buildable_m2": sum(row["measurements"]["outside_area_m2"] for row in tip
                                        if row["code"] == "space_outside_buildable"),
            "overlap_sum_m2": sum(row["measurements"]["overlap_area_m2"] for row in tip
                                  if row["code"] == "space_overlap"),
            "room_area_targets": len(targets),
            "mean_absolute_area_deviation_m2": mean(abs(row["area_deviation_m2"]) for row in targets) if targets else None,
            "max_absolute_area_deviation_m2": max((abs(row["area_deviation_m2"]) for row in targets), default=None),
            "room_targets_within_1pct": sum(abs(row["area_deviation_m2"]) <= .01 * row["brief_area_target"]["value"]
                                          for row in targets),
            "patient_rooms_aspect_above_2_5": sum(row["enclosing_long_m"] / row["enclosing_short_m"] > 2.5
                                                for row in patient_rooms),
            "approved_access_realized": sum(row["status"] == "realized" for row in direct),
            "approved_access_total": len(direct), "min_verified_opening_segment_m": min_door,
            "valid_exterior_entrances": len(audit["entrances"]["valid_exterior_entrance_ids"]),
            "assigned_target_pairs_total": sum(len(row["reached_ids"]) + len(row["missing_ids"])
                                               for row in audit["entrances"]["assignments"]),
            "assigned_target_pairs_reached": sum(len(row["reached_ids"]) for row in audit["entrances"]["assignments"]),
            "occupied_m2": occupied, "brief_gross_target_m2": audit["site"]["brief_dimensions"]["target_gross_floor_m2"]["value"],
            "estimated_gross_with_10pct_allowance_m2": occupied / .9,
            "bounds_m": list(footprint.bounds), "courtyard_holes_m2": sum(Polygon(ring).area
                for part in parts(footprint) for ring in part.interiors) if footprint.geom_type in ("Polygon", "MultiPolygon") else None,
            "corridor_m2": corridor_m2, "corridor_share": corridor_m2 / occupied,
            "primary_corridor_m2": sum(row["area_m2"] for row in audit["spaces"] if row["id"] in primary_ids),
            "waiting_area_m2": sum(row["area_m2"] for row in audit["spaces"] if row["type"] == "hall"),
            "continuous_group_count": sum(union.geom_type == "Polygon" for union in by_group.values()),
            "mean_group_bounding_fill": mean(union.area / union.envelope.area for union in by_group.values()),
            "patient_rooms": len(patient_rooms),
            "patient_rooms_with_exposed_wall": sum(plans[row["id"]].boundary.intersection(footprint.boundary).length > .5
                                                   for row in patient_rooms),
            "flows": path_statistics(audit),
            "flow_contacts": [{key: row[key] for key in ("kinds", "shared_path_m", "has_contact")}
                              for row in audit["flow_interactions"]]}


def displacement(first, second):
    a, b = ({row["id"]: shape(row) for row in layout["spaces"]} for layout in (first, second))
    footprints = [union_all(list(plans.values())) for plans in (a, b)]
    return {"mean_same_instance_centroid_displacement_m": mean(a[key].centroid.distance(b[key].centroid)
                                                               for key in a.keys() & b.keys()),
            "footprint_symmetric_difference_m2": footprints[0].symmetric_difference(footprints[1]).area}
