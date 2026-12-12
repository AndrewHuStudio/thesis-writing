"""Validate actual segments before admitting them to the passage graph."""

from collections import defaultdict

from shapely import LineString, Point, STRtree

from .routes import path_length, point_tuple, visible_path
from .shapes import LENGTH_EPS_M, finding


def declared_pairs(topology, kind):
    return {frozenset((row["from_id"], row["to_id"])) for row in topology["instance_plan"]["relations"]
            if row["kind"] == kind}


def opening_record(row, line):
    midpoint = line.interpolate(0.5, normalized=True)
    return {**{key: row[key] for key in ("id", "from_id", "to_id")}, "segment_m": row["segment"],
            "width_m": line.length, "midpoint_m": list(midpoint.coords[0]), "status": "valid"}


def exterior_path(line, shape, outdoor, footprint, anchor):
    if outdoor is None or footprint is None:
        return "exterior_geometry_unverified", None
    if not shape.boundary.covers(line) or not footprint.boundary.covers(line):
        return "exterior_opening_not_exposed", None
    path = visible_path(outdoor, tuple(anchor["point"]), point_tuple(line.interpolate(0.5, normalized=True)))
    return (None, path) if path else ("exterior_approach_blocked", None)


def shared_opening_problem(line, pair, geometry, spatial_index, space_ids):
    if pair in geometry.overlaps:
        return "opening_spaces_overlap"
    shared = geometry.contacts.get(pair)
    if shared is None or not shared.covers(line):
        return "opening_off_shared_boundary"
    for index in spatial_index.query(line, predicate="intersects"):
        identifier = space_ids[index]
        if identifier not in pair and line.intersection(geometry.spaces[identifier]).length > LENGTH_EPS_M:
            return "opening_intersects_third_space"
    return None


def audit_openings(layout, topology, geometry, issues):
    allowed, forbidden = (declared_pairs(topology, kind) for kind in ("access", "separate"))
    concept_forbidden = {frozenset((row["from_id"], row["to_id"])) for row in topology["relations"]
                         if row["kind"] == "separate"}
    nodes = {row["id"]: row["node_id"] for row in topology["instances"]}
    anchors = {row["id"]: row for row in layout["site"]["entrance_anchors"]}
    space_ids = list(geometry.spaces)
    spatial_index = STRtree(list(geometry.spaces.values()))
    outdoor = (geometry.site.difference(geometry.footprint)
               if geometry.site is not None and geometry.footprint is not None else None)
    rows = layout["openings"]
    lines = [LineString(row["segment"]) for row in rows]
    coincident = defaultdict(list)
    for i, j in sorted(zip(*STRtree(lines).query(lines, predicate="intersects"))):
        if i < j and lines[i].intersection(lines[j]).length > LENGTH_EPS_M:
            coincident[i].append(rows[j]["id"])
            coincident[j].append(rows[i]["id"])

    results = {}
    for index, (row, line) in enumerate(zip(rows, lines, strict=True)):
        start, end = row["from_id"], row["to_id"]
        ids = [start] if end is None else [start, end]
        pair, path = frozenset(ids), None
        record = opening_record(row, line)
        if line.length <= LENGTH_EPS_M:
            problem = "opening_degenerate"
        elif end is not None and (pair in forbidden or
                                  frozenset(nodes.get(key) for key in pair) in concept_forbidden):
            problem = "forbidden_opening"
        elif (end is not None and pair not in allowed) or (end is None and start not in anchors):
            problem = "unapproved_opening"
        elif pair - geometry.spaces.keys():
            problem = "opening_space_invalid"
        elif index in coincident:
            problem = "openings_overlap"
        elif end is None:
            problem, path = exterior_path(line, geometry.spaces[start], outdoor, geometry.footprint, anchors[start])
        else:
            problem = shared_opening_problem(line, pair, geometry, spatial_index, space_ids)

        if problem:
            record.update(status="invalid", reason=problem)
            values = {"width_m": line.length, "overlapping_opening_ids": coincident.get(index, [])}
            if end is None and start in anchors:
                values["approach_anchor_m"] = anchors[start]["point"]
            issues.append(finding(problem, [row["id"], *ids],
                                  "A declared opening is on its actual host boundary and permits passage",
                                  values=values, geometry=line))
        elif path:
            record["approach"] = {"anchor_m": anchors[start]["point"], "source": anchors[start]["origin"],
                                  "points_m": [list(point) for point in path], "length_m": path_length(path)}
        results[row["id"]] = record
    return results


def access_checks(topology, openings, anchors, geometry, issues):
    doors = defaultdict(list)
    for row in openings.values():
        if row["status"] == "valid":
            pair = frozenset((row["from_id"], row["to_id"]))
            doors[pair].append(row["id"])
    access = []
    for row in topology["instance_plan"]["relations"]:
        start, end = row["from_id"], row["to_id"]
        pair = frozenset((start, end))
        shared = geometry.contacts.get(pair)
        observed = doors[pair]
        result = row | {"opening_ids": observed}
        if pair <= geometry.spaces.keys():
            result["shared_wall_m"] = shared.length if shared is not None else 0.0
        if row["kind"] == "access" and not observed:
            issues.append(finding("required_access_missing", [start, end],
                                  "Each formal direct-access pair has at least one verified opening",
                                  values=result, geometry=shared,
                                  source={"key": "spatial_topology", "path": ["instance_plan", "relations"]}))
        result["status"] = ("realized" if observed else "missing") if row["kind"] == "access" else "no_valid_opening"
        access.append(result)
    origins = set()
    for anchor in anchors:
        identifier = anchor["id"]
        if doors[frozenset((identifier, None))]:
            origins.add(identifier)
        else:
            issues.append(finding("exterior_entrance_missing", [identifier],
                                  "An entrance has an exterior opening and a point path from its site anchor",
                                  values={"approach_anchor_m": anchor["point"]}, geometry=Point(anchor["point"]),
                                  source=anchor["origin"]))
    return access, origins
