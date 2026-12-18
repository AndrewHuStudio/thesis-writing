"""Topology-driven design strategies and revision-pinned site input, in metres."""

from copy import deepcopy
from dataclasses import asdict

from shapely import Polygon, union_all

from core.artifacts import Artifact, validate_value
from core.tools import SHORT_TEXT, ToolError, object_schema
from tools.design_brief import entries
from tools.layout_contract import (
    BRIEF_KEY,
    CURRENT_KEYS,
    INPUT_CONTRACT,
    ORIGIN,
    POLYGON,
    PROJECT_KEY,
    TOPOLOGY_KEY,
    check_coordinates,
    prepare_layout_input,
    row_index,
)
from tools.layout_embedding import Search, formal_graph, solve_embedding
from tools.layout_generation import Strategy, generate_candidate
from tools.layout_geometry.audit import fingerprint
from tools.layout_units import unit_input, service_project

FIXED = Artifact(
    entries(
        object_schema(
            id=SHORT_TEXT, kind={"enum": ["core", "landscape", "court"]}, polygon=POLYGON, origin=ORIGIN
        )
    )
)


class Snapshot:
    """Adapt Store's publication transaction to the existing read-only geometry API."""

    def __init__(self, read):
        self.rows = read(CURRENT_KEYS)

    def read(self, keys):
        return {k: self.rows[k] for k in keys}

    def describe(self, keys):
        # Store checks stale flags on all source revisions before the transaction can commit.
        return {k: (*pair, False) for k, pair in self.read(keys).items()}


def polygon(row):
    data = row["polygon"]
    g = Polygon(data["exterior"], data["holes"])
    if not g.is_valid or g.area <= 0:
        raise ToolError("invalid_layout_site", "Provide valid positive-area metric polygons")
    return g


def polygon_data(g):
    def ring(line):
        return [list(pt) for pt in list(line.coords)[:-1]]

    return {"exterior": ring(g.exterior), "holes": [ring(r) for r in g.interiors]}


def project_input(snapshot, revisions):
    rev, project = snapshot.rows[PROJECT_KEY]
    _, topology = snapshot.rows[TOPOLOGY_KEY]
    if not isinstance(project, dict) or not isinstance(project.get("layout_site"), dict):
        raise ToolError(
            "missing_layout_site",
            "Supply project.layout_site with metre frame, boundary, buildable areas and anchors",
        )
    if rev != revisions["project_revision"]:
        raise ToolError("stale_dependency", f"Use project revision {rev}")
    site = deepcopy(project["layout_site"])
    site["project_revision"] = rev
    anchors = site.get("entrance_anchors")
    entrances = [
        r["id"] for r in (topology or {}).get("instances", []) if r["semantics"]["type"] == "entrance"
    ]
    if isinstance(anchors, list) and len(anchors) == len(entrances) == 1 and isinstance(anchors[0], dict):
        anchors[0].setdefault("id", entrances[0])
    request = {"site": site, **{k: revisions[k] for k in ("brief_revision", "topology_revision")}}
    validate_value("layout_input", INPUT_CONTRACT, request, snapshot.read)
    check_coordinates(site)
    boundary = polygon(site["boundary"])
    envelope = union_all([polygon(r) for r in site["buildable_areas"]])
    if not boundary.covers(envelope):
        raise ToolError("invalid_layout_site", "Buildable area extends outside the supplied site boundary")
    fixed = project.get("fixed_objects", [])
    validate_value("fixed_objects", FIXED, fixed, snapshot.read)
    check_coordinates(fixed)
    row_index(fixed, "Fixed object")
    if fixed:
        usable = envelope.difference(union_all([polygon(r) for r in fixed]))
        if usable.is_empty:
            raise ToolError("no_buildable_area", "Fixed objects exclude the entire buildable site")
        site["buildable_areas"] = [
            {
                "polygon": polygon_data(g),
                "origin": {
                    "kind": "project_record",
                    "reference": f"project r{rev} layout_site.buildable_areas minus fixed_objects",
                },
            }
            for g in getattr(usable, "geoms", [usable])
        ]
    prepared = prepare_layout_input(snapshot, request)
    return request, prepared, service_project(project, prepared[BRIEF_KEY])


def feasibility(prepared, project, *, instance_limit=60):
    rooms = prepared[BRIEF_KEY]["rooms"]
    instances = prepared[TOPOLOGY_KEY]["instances"]
    pending = [r["id"] for r in rooms if r["unit_net_m2"]["value"] is None]
    if pending:
        return {"status": "missing_input", "missing_net_area": pending}
    missing_counts = [r["id"] for r in rooms if r["count"]["value"] is None]
    if missing_counts:
        return {"status": "missing_input", "missing_quantities": missing_counts}
    minimum = project.get("minimum_waiting_seats", 0)
    if type(minimum) is not int or minimum < 0:
        raise ToolError("invalid_waiting_capacity", "Supply a nonnegative integer minimum_waiting_seats")
    waiting = [r for r in instances if r["semantics"]["type"] == "hall" and r["room_id"]]
    areas = {r["id"]: r["unit_net_m2"]["value"] for r in rooms}
    if minimum and not waiting:
        return {"status": "missing_input", "reason": "A seat target needs a programmed waiting hall"}
    if condition := unit_input(project, instances, areas):
        return condition
    available_wait = sum(areas[r["room_id"]] for r in waiting)
    if minimum * 0.6 * 1.2 > available_wait + 1e-6:
        return {
            "status": "area_conflict",
            "rule": "seat footprint before door and route reserves",
            "minimum_seats": minimum,
            "each_seat_m": [0.6, 1.2],
            "required_lower_bound_m2": minimum * 0.72,
            "target_net_m2": available_wait,
            "shortfall_m2": round(minimum * 0.72 - available_wait, 6),
            "room_ids": sorted({r["room_id"] for r in waiting}),
            "instance_ids": [r["id"] for r in waiting],
        }
    if len(instances) > instance_limit:
        return {
            "status": "unsupported",
            "reason": f"Formal search is limited to {instance_limit} instances",
            "count": len(instances),
        }
    total = sum(r["count"]["value"] * r["unit_net_m2"]["value"] for r in rooms)
    available = union_all([polygon(r) for r in prepared["site"]["buildable_areas"]]).area
    if total > available + 1e-6:
        return {
            "status": "area_conflict",
            "target_net_m2": total,
            "available_m2": available,
            "excess_m2": total - available,
            "room_ids": [r["id"] for r in rooms],
        }
    return None


def generate(snapshot, request, prepared, options):
    """No original room positions, image doors, group tables or archive directories."""
    project = snapshot.read([PROJECT_KEY])[PROJECT_KEY][1] or {}
    if conflict := feasibility(prepared, project):
        return None, conflict
    topology = prepared[TOPOLOGY_KEY]
    graph = formal_graph(topology)
    types = {i["id"]: i["semantics"]["type"] for i in topology["instances"]}
    heads = sorted(
        {
            peer
            for key in graph
            if types[key] == "entrance"
            for peer in graph[key]
            if types[peer] == "corridor"
        }
    )
    strategy = options["strategy"]
    attempts = []
    methods = (
        ("balanced", "spine")
        if strategy in ("auto", "balanced")
        else ("spine",) if strategy == "spine" else ()
    )
    for method in methods:
        parameters = Strategy(
            method,
            options.get("depth_mm", 4500),
            0,
            0,
            reverse_clusters=options.get("reverse", False),
            main_width_mm=3000,
        )
        try:
            layout, info = generate_candidate(snapshot, request, heads, parameters)
            attempts.append({"strategy": method, "config": asdict(parameters), **info})
            if (
                not info["unplaced_openings"]
                and info["outside_area_estimate_m2"] < 1e-6
                or strategy == "spine"
                or (strategy == "balanced" and method == "spine")
            ):
                return identify(layout), {"status": "generated", "attempts": attempts}
        except ToolError as error:
            if error.code != "unsupported_layout_graph":
                raise
            attempts.append({"strategy": method, "reason": str(error), "ids": error.affected_entities})
            if strategy == "spine" or (strategy == "balanced" and method == "spine"):
                return None, {"status": "unsupported", "attempts": attempts}
    config = Search(
        "frontage" if strategy == "frontage" else "compact",
        4,
        workers=1,
        first=True,
        area_tolerance=0,
        bend_busiest=options.get("bend", False),
    )
    layout, info = solve_embedding(snapshot, request, config)
    attempts.append({"strategy": "embedding", "config": asdict(config), **info})
    if layout is None:
        status = {
            "nonplanar": "topology_conflict",
            "dimension_domain_empty": "dimension_domain_empty",
            "infeasible": "infeasible_in_model",
        }.get(info["status"], "search_miss")
        return None, {"status": status, "attempts": attempts}
    return identify(layout), {"status": "generated", "attempts": attempts}


def identify(layout):
    for door in layout["openings"]:
        pair = sorted([door["from_id"], door["to_id"] or "outside"])
        door["id"] = "door_" + fingerprint(pair)[:20]
    return layout
