"""Assess a floor_layout against a pinned formal brief and ready topology."""

from collections import defaultdict
from hashlib import sha256
import json

from shapely import __version__ as shapely_version, geos_version_string
from shapely.errors import GEOSException

from core.artifacts import Artifact, validate_value
from core.tools import ToolError
from tools.layout_contract import (BRIEF_KEY, FLOOR_LAYOUT, INPUT_FIELDS, LAYOUT_KEY, TOPOLOGY_KEY,
                                   check_coordinates, check_layout_spaces, layout_dependencies, prepare_layout_input)

from .criteria import evaluate_rules, load_rules, textual_checks
from .openings import access_checks, audit_openings
from .routes import RouteTracer, declared_paths, entrance_checks, flow_interactions
from .shapes import AREA_EPS_M2, LENGTH_EPS_M, dimensions, finding, measure_geometry


METHOD_VERSION = 1
LAYOUT_STRUCTURE = Artifact(FLOOR_LAYOUT.schema)


def fingerprint(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode("utf-8")).hexdigest()


def current_layout(store, revision):
    if type(revision) is not int or revision < 1:
        raise ToolError("invalid_layout_revision", "Provide a positive floor_layout revision")
    actual, value, stale = store.describe([LAYOUT_KEY])[LAYOUT_KEY]
    if revision != actual or stale:
        raise ToolError("stale_layout_revision", f"Use a current floor_layout revision (latest revision: {actual})")
    return value


def space_measurements(layout, topology, brief, shapes, issues):
    instances = {row["id"]: row for row in topology["instances"]}
    rooms = {row["id"]: row for row in brief["rooms"]}
    measured = {}
    for row in layout["spaces"]:
        identifier, room_id = row["id"], row["room_id"]
        instance = instances[identifier]
        result = {"id": identifier, "room_id": room_id, "node_id": instance["node_id"], "name": instance["name"],
                  "type": instance["semantics"]["type"], "group_id": instance["group_id"], "status": "invalid"}
        target = rooms[room_id]["unit_net_m2"] if room_id is not None else None
        result["brief_area_target"] = target
        if (shape := shapes.get(identifier)) is not None:
            result.update(dimensions(shape), status="measured")
            if target is not None and target["value"] is not None:
                difference = shape.area - target["value"]
                result["area_deviation_m2"] = difference
                if abs(difference) > AREA_EPS_M2:
                    issues.append(finding("room_net_area_deviation", [identifier, room_id],
                                          "Compare polygon net area to the formal per-room target",
                                          values={"measured_m2": shape.area, "target_m2": target["value"],
                                                  "difference_m2": difference}, severity="warning",
                                          source={"key": BRIEF_KEY, "room_id": room_id, **target}))
        measured[identifier] = result
    return measured


def relation_measurement(source, left, right, kind, geometry, issues):
    a, b = left & geometry.spaces.keys(), right & geometry.spaces.keys()
    actual = []
    for pair, line in geometry.contacts.items():
        start, end = sorted(pair)
        if (start in a and end in b) or (end in a and start in b):
            actual.append(([start, end], line.length))
    result = {"source": source, "kind": kind, "from_instance_ids": sorted(left), "to_instance_ids": sorted(right),
              "shared_walls": [{"instance_ids": pair, "length_m": length} for pair, length in sorted(actual)]}
    comparable = bool(a and b and (a != b or len(a) > 1))
    if kind == "adjacent":
        status = "observed" if actual else "not_observed" if comparable and a == left and b == right else "not_evaluated"
        result["status"] = status
        if status == "not_observed":
            issues.append(finding("adjacency_without_shared_wall", sorted(left | right),
                                  "At least one pair of distinct instances shares a positive-length boundary",
                                  values={"shared_wall_count": 0}, source=source, severity="warning"))
    else:
        candidates = ((geometry.spaces[start].distance(geometry.spaces[end]), start, end)
                      for start in sorted(a) for end in sorted(b) if start != end)
        if nearest := min(candidates, default=None):
            result.update(status="measured", closest_instance_ids=list(nearest[1:]), boundary_gap_m=nearest[0])
        else:
            result["status"] = "not_evaluated"
    return result


def spatial_preferences(topology, brief, geometry, issues):
    by_node, by_brief = defaultdict(set), defaultdict(set)
    rooms = {row["id"]: row["group_id"] for row in brief["rooms"]}
    for row in topology["instances"]:
        identifier, room = row["id"], row["room_id"]
        by_node[row["node_id"]].add(identifier)
        if room is not None:
            by_brief[room].add(identifier)
            by_brief[rooms[room]].add(identifier)
    measures = []
    for key, rows, field, index in ((TOPOLOGY_KEY, topology["relations"], "kind", by_node),
                                    (BRIEF_KEY, brief["relationships"], "relation", by_brief)):
        for row in rows:
            if row[field] in {"adjacent", "near"}:
                measures.append(relation_measurement({"key": key, "record": row}, index[row["from_id"]],
                                                     index[row["to_id"]], row[field], geometry, issues))
    return measures


def audit_layout(store, candidate=None, *, revision=None, criteria=None):
    """Measure an offline candidate or one current saved revision, without writing to Store."""
    if (candidate is None) == (revision is None):
        raise ToolError("invalid_layout_input", "Provide a candidate or one current floor_layout revision")
    if revision is not None:
        candidate = current_layout(store, revision)
    validate_value(LAYOUT_KEY, LAYOUT_STRUCTURE, candidate, store.read)
    check_coordinates(candidate)
    handoff = prepare_layout_input(store, {key: candidate[key] for key in INPUT_FIELDS})
    brief, topology = handoff[BRIEF_KEY], handoff[TOPOLOGY_KEY]
    check_layout_spaces(candidate, topology)
    requested_rules = [] if criteria is None else criteria
    rules = load_rules(requested_rules, candidate, brief, topology)
    try:
        result = measure_layout(candidate, brief, topology, rules)
        # Catch non-finite results from pathological scales at the numerical boundary.
        json.dumps(result, allow_nan=False)
    except (GEOSException, OverflowError, ValueError) as error:
        raise ToolError("layout_geometry_computation_error", f"Cannot measure the supplied geometry: {error}") from error
    return {"schema_version": 1, "method_version": METHOD_VERSION, "layout_schema_version": candidate["schema_version"],
            "runtime": {"shapely": shapely_version, "geos": geos_version_string},
            "layout": {"key": LAYOUT_KEY, "revision": revision, "sha256": fingerprint(candidate)},
            "sources": [{"key": key, "revision": version} for key, version in layout_dependencies(candidate)],
            "criteria_sha256": fingerprint(requested_rules),
            "tolerances": {"length_m": LENGTH_EPS_M, "area_m2": AREA_EPS_M2},
            "assessment_scope": "schematic_geometry_and_explicit_rules",
            **result}


def measure_layout(candidate, brief, topology, rules):
    issues = []
    geometry = measure_geometry(candidate, issues)
    measured = space_measurements(candidate, topology, brief, geometry.spaces, issues)
    openings = audit_openings(candidate, topology, geometry, issues)
    access, origins = access_checks(topology, openings, candidate["site"]["entrance_anchors"], geometry, issues)
    tracer = RouteTracer(geometry.spaces, openings)
    entrances = entrance_checks(topology, tracer, origins, issues)
    paths = declared_paths(topology, tracer, origins, issues)
    preferences = spatial_preferences(topology, brief, geometry, issues)
    checks = evaluate_rules(rules, measured, geometry, openings, tracer, topology, issues)
    site = candidate["site"]
    return {
        "status": "failed" if any(issue["severity"] == "error" for issue in issues) else "passed",
        "site": {"site_area_m2": geometry.site.area if geometry.site is not None else None,
                 "buildable_area_m2": geometry.buildable.area if geometry.buildable is not None else None,
                 "occupied_union_m2": geometry.footprint.area if geometry.footprint is not None else None,
                 "brief_dimensions": brief["site"], "frame": site["frame"],
                 "origins": {"boundary": site["boundary"]["origin"],
                             "buildable_areas": [row["origin"] for row in site["buildable_areas"]]}},
        "spaces": list(measured.values()), "openings": list(openings.values()), "access": access,
        "shared_walls": [{"instance_ids": sorted(pair), "length_m": line.length}
                         for pair, line in sorted(geometry.contacts.items(), key=lambda item: sorted(item[0]))],
        "entrances": entrances, **paths, "flow_interactions": flow_interactions(paths["circulation"]),
        "spatial_preferences": preferences, "criteria": checks,
        "professional_text": textual_checks(brief, topology, rules),
        "not_evaluated": ["gross_floor_area_with_walls", "door_leaf_and_hardware",
                          "clinical_operations_and_code_compliance", "flow_separation_and_capacity"],
        "issues": issues,
    }
