"""Coverage, capacity and walkability of explicitly commissioned waiting units."""

from collections import Counter
from functools import lru_cache

import networkx as nx
from jsonschema import Draft202012Validator

from core.tools import ToolError, object_schema
from tools.design_brief import IDENTIFIER, entries
from tools.layout_contract import INSTANCE_ID
from tools.layout_geometry.routes import RouteTracer

UNIT = object_schema(
    hall=INSTANCE_ID,
    serves=entries(IDENTIFIER, 1) | {"uniqueItems": True},
    minimum_seats={"type": "integer", "minimum": 1},
)


@lru_cache(64)
def catchments(halls, clinics):
    """Assign whole consultation rows to halls. A single worker makes independent replay stable."""
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    total = sum(n for _, _, n in clinics)
    capacity = sum(n for _, _, n in halls)
    assign = {
        (i, j): model.new_bool_var(f"x{i}_{j}") for i in range(len(clinics)) for j in range(len(halls))
    }
    penalties = []
    for i, (_, group, n) in enumerate(clinics):
        model.add_exactly_one(assign[i, j] for j in range(len(halls)))
        for j, (_, g, _) in enumerate(halls):
            if g != group:
                penalties.append(assign[i, j] * n * capacity * 2)
    for j, (_, _, seats) in enumerate(halls):
        load = sum(n * assign[i, j] for i, (_, _, n) in enumerate(clinics))
        model.add(load >= 1)
        deviation = model.new_int_var(0, total * capacity, f"spread{j}")
        model.add_abs_equality(deviation, capacity * load - total * seats)
        penalties.append(deviation)
    model.minimize(sum(penalties))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 2029
    solver.parameters.max_deterministic_time = 0.3
    if solver.solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ToolError("unsupported", "No complete whole-row service assignment within search budget")
    return tuple(
        tuple(k for i, (k, _, _) in enumerate(clinics) if solver.value(assign[i, j]))
        for j in range(len(halls))
    )


def service_project(project, brief):
    """A derived view only. Never replace explicit service or infer seats from drawing pixels."""
    spec = project.get("joint_program") or {}
    if spec.get("engine") != "district" or "hall_minima" not in spec:
        return project
    if "waiting_units" in project:
        raise ToolError("ambiguous_service", "Give explicit waiting units or hall_minima, not both")
    minima = spec["hall_minima"]
    types = spec.get("room_types", {})

    def rows(kind):
        return sorted(
            (r["id"], r["group_id"], r["count"]["value"])
            for r in brief["rooms"]
            if types.get(r["id"]) == kind
        )

    programmed = rows("hall")
    clinics = tuple(rows("consultation"))
    if (
        not isinstance(minima, dict)
        or not programmed
        or len(programmed) > 16
        or set(minima) != {f"brief:{k}:1" for k, _, _ in programmed}
        or any(n != 1 for _, _, n in programmed)
        or any(type(n) != int or not 1 <= n <= 100000 for n in minima.values())
        or not clinics
        or any(not n for _, _, n in clinics)
        or sum(n for _, _, n in clinics) > 320
    ):
        raise ToolError(
            "missing_input", "Need each programmed hall with a seat minimum and confirmed counts"
        )
    halls = tuple((k, g, minima[f"brief:{k}:1"]) for k, g, _ in programmed)
    chosen = catchments(halls, clinics)
    return project | dict(
        waiting_units=[
            dict(hall=f"brief:{k}:1", serves=list(chosen[j]), minimum_seats=n)
            for j, (k, _, n) in enumerate(halls)
        ]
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
