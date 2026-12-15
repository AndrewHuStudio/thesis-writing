"""Coverage, capacity and walkability of explicitly commissioned waiting units."""

from collections import Counter

import networkx as nx
from jsonschema import Draft202012Validator

from core.tools import object_schema
from tools.design_brief import IDENTIFIER, entries
from tools.layout_contract import INSTANCE_ID
from tools.layout_geometry.routes import RouteTracer

UNIT = object_schema(
    hall=INSTANCE_ID,
    serves=entries(IDENTIFIER, 1) | {"uniqueItems": True},
    minimum_seats={"type": "integer", "minimum": 1},
)


def unit_input(project, instances, areas):
    units = project.get("waiting_units")
    halls = {r["id"]: r["room_id"] for r in instances if r["semantics"]["type"] == "hall" and r["room_id"]}
    clinics = {r["room_id"] for r in instances if r["semantics"]["type"] == "consultation"}
    if units is None and (len(halls) < 2 or not project.get("minimum_waiting_seats")):
        return None
    issue = next(Draft202012Validator(entries(UNIT, 1)).iter_errors(units), None)
    if (
        issue
        or Counter(u["hall"] for u in units) != Counter(halls.keys())
        or (Counter(key for u in units for key in u["serves"]) != Counter(clinics))
    ):
        return dict(
            status="missing_input",
            reason="Assign every programmed waiting hall once and cover each "
            "consultation room ID exactly once using waiting_units (hall, serves, minimum_seats)",
            halls=sorted(halls),
            consultations=sorted(clinics),
        )
    for unit in units:
        target = areas[halls[unit["hall"]]]
        minimum = unit["minimum_seats"] * 0.72
        if target + 1e-6 < minimum:
            return dict(
                status="area_conflict",
                unit=unit,
                required_lower_bound_m2=minimum,
                target_net_m2=target,
                shortfall_m2=round(minimum - target, 6),
            )
    return None


def check_units(project, topology, report, waits, rooms, blocks):
    """Keep each service catchment separate. Reserve public transit permissions on both legs."""
    graph = nx.Graph()
    graph.add_nodes_from(rooms)
    graph.add_edges_from(
        (d["from_id"], d["to_id"]) for d in report["openings"] if d["status"] == "valid" and d["to_id"]
    )
    tracer = RouteTracer(rooms, {d["id"]: d for d in report["openings"]})
    defaults = {r["id"] for r in topology["instances"] if r["semantics"]["type"] in ("corridor", "hall")}
    denied = set(project.get("prohibited_transit", []))
    for unit in project["waiting_units"]:
        hall = unit["hall"]
        seats = len(waits[hall]["seats"])
        if seats < unit["minimum_seats"]:
            blocks.append(["unit_capacity", [hall, seats, unit["minimum_seats"]]])
        paths = {}
        for target in topology["instances"]:
            if target["room_id"] not in unit["serves"]:
                continue
            key = target["id"]
            permissions = [
                set(a["transit_ids"])
                for a in report["entrances"]["assignments"]
                if {key, hall} <= set(a["reached_ids"]) and not a["missing_ids"]
            ]
            if not topology["entrance_assignments"]:
                permissions = [defaults]
            for transit in permissions:
                sub = graph.subgraph((transit - denied) | {hall, key})
                if not nx.has_path(sub, hall, key):
                    continue
                route = nx.shortest_path(sub, hall, key)
                if tracer.trace(route, minimum_width=1.2)["status"] == "realized":
                    paths[key] = route
                    break
            if key not in paths:
                blocks.append(["unit_service_path", [hall, key]])
        waits[hall].update(service=unit, paths=paths)
