"""Independent readback of measured-programme layouts. No clinical or regulatory verdict."""

from collections import Counter, defaultdict
from itertools import combinations

import networkx as nx
from shapely import LineString, Point, union_all, box
from shapely.geometry import shape

from tools.layout_geometry.audit import fingerprint
from tools.layout_equipment import equipment, station
from tools.layout_use import clinical, dual_room, waiting_test
from . import network_geometry
from .program import Program, Unsupported
from .navigation import Navigation, approach
from .portals import materialize, metres

WALK = {"door", "open_passage", "continuous", "exterior"}


def check_interfaces(p, plan, rooms):
    scale = p.mm / 1000
    shell = metres(p.shell, scale)
    rejected = list(plan["issues"])
    verified = []
    rows = {r["relation"]: r for r in plan["relations"]}
    for edge in p.edges:
        key = edge["id"]
        witnesses = rows[key]["witnesses"]
        a, b = edge["source"], edge["target"]
        wall = rooms[b].boundary.intersection(rooms[a].boundary if a else shell.boundary)
        expected = edge.get("evidence") or ([key] if a is None else [None])
        if wall.length <= 1e-6 or [w["id"] for w in witnesses] != expected:
            rejected.append([key, "missing contact or opening"])
            continue
        for witness in witnesses:
            line = LineString(witness["segment_m"])
            invalid = not wall.buffer(1e-6).covers(line)
            if a is None:
                anchor = p.entries[key]
                invalid |= (
                    anchor["target"] != b
                    or line.centroid.distance(Point([u * scale for u in anchor["wall"]])) > 1e-6
                )
            if witness["purpose"] in WALK:
                invalid |= abs(line.length - 1.2) > 1e-6 or any(
                    not approach(rooms[k], witness["segment_m"]) for k in (a, b) if k
                )
            elif edge["type"] == "service":
                invalid |= witness["purpose"] != "service" or abs(line.length - 0.9) > 1e-6
            if invalid:
                rejected.append([key, "invalid witness"])
            elif witness["purpose"] in WALK:
                verified.append(witness)
    if len({w["id"] for w in plan["doors"]}) != len(plan["doors"]):
        rejected.append(["doors", "duplicate IDs"])
    for a, b in combinations(plan["doors"], 2):
        if LineString(a["segment_m"]).distance(LineString(b["segment_m"])) < 0.04999:
            rejected.append([a["id"], b["id"], "overlap"])
    return verified, rejected


def circulation(p, rooms, verified):
    """Witness travel between pairs of openings within a common circulation space."""
    graph = nx.Graph()
    entries, faces, paths = {}, defaultdict(list), []
    for i, w in enumerate(verified):
        graph.add_node(i)
        a, b = w["from_id"], w["to_id"]
        faces[a].append(i)
        if b:
            faces[b].append(i)
        else:
            entries[w["id"]] = i
    for k, indices in sorted(faces.items()):
        if p.spaces[k]["type"] not in ("entrance", "hall", "corridor", "vestibule"):
            continue
        navigator = Navigation(rooms[k])
        links = nx.utils.UnionFind(indices)
        for u, v in combinations(indices, 2):
            if links[u] == links[v]:
                continue
            path = navigator.path(*(verified[j]["segment_m"] for j in (u, v)))
            if path:
                graph.add_edge(u, v)
                links.union(u, v)
                paths.append(
                    {"space_id": k, "points_m": path, "relations": [verified[j]["relation"] for j in (u, v)]}
                )
    reached = {
        key: sorted(
            {
                s
                for j in nx.node_connected_component(graph, i)
                for s in (verified[j]["from_id"], verified[j]["to_id"])
                if s
            }
        )
        for key, i in entries.items()
    }
    return reached, paths


def review(p, plan, normalized):
    scale = p.mm / 1000
    rooms = {k: metres(shape(r), scale) for k, r in plan["rooms_px"].items()}
    footprint = union_all(list(rooms.values()))
    errors = {k: abs(g.area / scale**2 / p.area[k] - 1) for k, g in rooms.items()}
    gaps = {
        "outside": (footprint - metres(p.shell, scale)).area,
        "interference": (footprint & metres(union_all(p.fixed), scale)).area,
        "overlap": max(0, sum(r.area for r in rooms.values()) - footprint.area),
    }
    changed = [k for k, g in p.cores.items() if rooms[k].hausdorff_distance(metres(g, scale)) > 1e-6]
    verified, issues = check_interfaces(p, plan, rooms)
    reached, paths = circulation(p, rooms, verified)
    unchecked = [
        r["relation"] for r in plan["relations"] if any(w["purpose"] == "contact" for w in r["witnesses"])
    ]
    area_ok = max(errors.values()) <= 0.01
    valid = not changed and set(rooms) == set(p.area) and all(g.is_valid for g in rooms.values())
    result = dict(
        instances=len(rooms),
        cores=len(p.cores),
        fixed=len(p.fixed),
        max_relative_error=max(errors.values()),
        inventory=valid,
        area=area_ok,
        conflicts_solver_units2=gaps,
        geometry=valid and area_ok and max(gaps.values()) <= 1e-6,
        relations=len(p.edges),
        interface_errors=len(issues),
        contact_only=len(unchecked),
        external=len(reached),
        purposes=dict(Counter(w["purpose"] for row in plan["relations"] for w in row["witnesses"])),
        reached_any=len(set().union(*reached.values())),
        transit_links=len(paths),
        use="normalized_only" if normalized else "limited_room_and_seat_probes",
    )
    seats, fit, equipment_results = {}, {}, {}
    if not normalized:
        for k, row in p.spaces.items():
            if row["type"] == "hall":
                seats[k] = waiting_test(
                    k, rooms[k], {"openings": verified, "circulation": [{"kind": "patient", "parts": paths}]}
                )["seats"]
            if row["type"] == "consultation":
                doors = [
                    dict(
                        id=w["id"],
                        from_id=w["from_id"],
                        to_id=w["to_id"],
                        segment=[[round(a, 3) for a in point] for point in w["segment_m"]],
                    )
                    for w in verified
                    if k in (w["from_id"], w["to_id"])
                ]
                g = rooms[k]
                fit[k] = (
                    clinical(box(*(round(v, 3) for v in g.bounds)), doors, "consultation", False)
                    if g.equals(g.envelope)
                    else None
                )
                if len(doors) == 2 and g.equals(g.envelope) and all(d["to_id"] for d in doors):
                    rect = box(*(round(v, 3) for v in g.bounds))
                    fit[k] = station(dual_room(rect, doors, rooms, k, False), rect)
        equipment_results = equipment(
            rooms,
            {k: r["type"] for k, r in p.spaces.items() if r["level"] == "room"},
            [w for w in verified if w["id"]],
        )
        result.update(
            equipment=dict(Counter(row["status"] for row in equipment_results.values())),
            consultation_witnesses=sum(map(bool, fit.values())),
            consultation_count=len(fit),
            seats=sum(map(len, seats.values())),
            hall_trials=len(seats),
            halls_without_seating=sorted(k for k, rows in seats.items() if not rows),
        )
    return dict(
        summary=result,
        area_errors=errors,
        changed_cores=changed,
        issues=issues,
        contact_only=unchecked,
        reach_by_entrance=reached,
        paths=paths,
        seats=seats,
        furniture=fit,
        equipment=equipment_results,
    )


def relayout(records, *, normalized, categories=None, opening_kinds=None, **options):
    """Rebuild from dimensions and topology. Only surveyed opening classifications can authorize continuity."""
    spaces = records["brief"]["instances"]
    if any(
        set(row) - {"id", "name", "level", "type", "scope", "area_px2", "area_ratio", "area_m2"}
        for row in spaces
    ):
        raise Unsupported("Only programme records without room outlines are accepted")
    p = Program(records)
    if len(p.area) != len(spaces) or not p.area or min(p.area.values()) <= 0 or p.mm <= 0:
        raise Unsupported("Supply positive areas, a scale basis and unique identifiers")
    raw, generation = network_geometry(records, **options)
    plan = materialize(p, raw, categories or {}, opening_kinds or {})
    plan["normalized_only"] = normalized
    return {
        "input_sha256": fingerprint(records),
        "generation": generation,
        "geometry": plan,
        "assessment": review(p, plan, normalized),
    }
