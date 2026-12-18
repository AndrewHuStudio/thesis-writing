"""Reconstruct permitted travel via issued portals. No path uses a proposed spatial edge."""

from collections import Counter, defaultdict
from itertools import pairwise
from math import dist

import networkx as nx

from tools.layout07.districts import PUBLIC
from tools.layout07.network import DELIVERY
from tools.layout10.routes import ENTRY, Aisles, PortalGraph, midpoint, statistics
from tools.layout_geometry.routes import visible_path

ARRIVALS = {"patient", "emergency", "ambulance", "specialty", "inpatient"}
STAFF = {"staff", "logistics", "waste"}
CIRCULATION = {"corridor", "lobby", "vestibule"}
TRANSIT = CIRCULATION | {"hall"}


def outside_path(anchor, row, door, outside, outset):
    centre = midpoint(*door["segment"])
    foot = list(centre)
    p, q = door["segment"]
    axis = 0 if p[0] == q[0] else 1
    foot[axis] += (-1 if abs(foot[axis] - row["box"][axis]) <= 1e-6 else 1) * outset
    leg = visible_path(outside, tuple(anchor["point"]), tuple(foot))
    if leg:
        return [list(v) for v in [*leg, centre]]


def entries(project, rooms, doors, outside, outset, issues):
    anchors = project["layout_site"]["entrance_anchors"]
    found = {}
    outside = outside.simplify(1e-7).buffer(1e-7, join_style="mitre")
    for a in sorted(anchors, key=lambda x: x["id"]):
        key = a["id"]
        role = a.get("role", ENTRY.get(key))
        if role not in ARRIVALS | STAFF:
            issues.append("unknown_role:" + key)
            continue
        choices = [d for d in doors if d["spaces"][1] == key]
        if not choices:
            issues.append("missing_entrance:" + key)
            continue
        if len(choices) > 1 or key in found or key in rooms:
            issues.append("ambiguous_entrance:" + key)
            continue
        d = choices[0]
        rid = d["spaces"][0]
        row = rooms[rid]
        first = a.get("first")
        if row["kind"] not in TRANSIT or d["kind"] == "window" or d["role"] != role:
            issues.append("wrong_entrance:" + d["id"])
            continue
        if first and rid != first:
            issues.append("first_space:" + key + "/" + rid)
        path = outside_path(a, row, d, outside, outset)
        if not path:
            issues.append("approach_blocked:" + d["id"])
            continue
        found[key] = {
            "role": role,
            "door": d["id"],
            "first": rid,
            "kind": row["kind"],
            "groups": a.get("groups") or [],
            "primary": bool(a.get("primary")),
            "point": list(a["point"]),
            "approach": path,
            "approach_m": round(sum(dist(p, q) for p, q in pairwise(path)), 6),
        }
    patients = [k for k, e in found.items() if e["role"] == "patient"]
    if not patients:
        issues.append("missing_patient_entrance")
    elif not any(found[k]["primary"] for k in patients):
        main = [k for k in patients if not found[k]["groups"]]
        if len(main) == 1 or len(patients) == 1:
            found[(main or patients)[0]]["primary"] = True
        else:
            issues.append("ambiguous_primary")
    elif sum(found[k]["primary"] for k in patients) > 1:
        issues.append("ambiguous_primary")
    return found


def build_networks(project, rooms, doors, items, origins):
    # Only the travel engine sees a lobby as a transit surface, with its own fixtures and portals.
    rows = {k: r | {"kind": "corridor"} if r["kind"] in CIRCULATION else r for k, r in rooms.items()}
    aisles = Aisles(rows, items, doors)
    forbidden = set(project.get("prohibited_transit", ()))
    patients = {k for k, a in origins.items() if a["role"] in ARRIVALS}
    employees = {k for k, a in origins.items() if a["role"] == "staff"}
    supplies = {k for k, a in origins.items() if a["role"] == "logistics"}
    waste = {k for k, a in origins.items() if a["role"] == "waste"}
    main = {k for k in patients if origins[k]["primary"] and origins[k]["role"] == "patient"}
    choices = {
        "patient": patients,
        "staff": employees or main,
        "logistics": supplies or employees or main,
        "waste": waste or supplies or employees or main,
    }
    cache, networks = {}, defaultdict(dict)
    for role, keys in choices.items():
        mode = "logistics" if role == "waste" else role
        exclude = forbidden.copy()
        if mode == "patient":
            exclude.update(k for k, r in rows.items() if r.get("zone") == "back")
        for key in sorted(keys):
            if (mode, key) not in cache:
                cache[mode, key] = PortalGraph(mode, rows, doors, key, aisles, exclude)
            networks[role][key] = cache[mode, key]
    return networks


def best_path(graphs, goal):
    options = []
    for key, g in graphs.items():
        costs = g.search(key)[0]
        if goal in costs:
            options.append((costs[goal], key))
    if options:
        return graphs[min(options)[1]]


def workforce(rooms, kinds, networks, trips, issues):
    for key, row in rooms.items():
        typ = row["kind"]
        role = "staff"
        if typ in DELIVERY:
            role = "waste" if typ == "waste_handling" else "logistics"
        graph = best_path(networks[role], key)
        if graph is None:
            issues.append(role + "_unreachable:" + key)
            continue
        if typ in TRANSIT:
            continue
        # Staff and supply movements are inbound. Waste must leave the building.
        stops = [key, graph.origin] if role == "waste" else [graph.origin, key]
        travel = graph.itinerary(stops, key)
        trips["staff" if role == "staff" else "logistics"].append(travel)
        if typ == "sterile_supply":
            trips["clean"].append(travel)
        if role == "waste":
            trips["waste"].append(travel)

    if networks["staff"]:
        graph = next(iter(networks["staff"].values()))
        for goal in kinds["consultation"]:
            base = [
                k
                for k in kinds["triage"] + kinds["nurse_station"]
                if rooms[k]["group"] == rooms[goal]["group"]
            ]
            if base:
                station = min(base, key=lambda k: graph.cost(k, goal))
                path = graph.itinerary([station, goal], goal)
                if path:
                    trips["station"].append(path)
                else:
                    issues.append("station_unreachable:" + goal)


def public_network(graphs):
    reached = set()
    for k, graph in graphs.items():
        reached.update(graph.search(k)[0].keys() & set(graph.transit))
    if not graphs:
        return {"cycles": 0, "junctions": 0, "bridges": 0}
    public = next(iter(graphs.values())).transit.subgraph(reached)
    return {
        "cycles": public.number_of_edges() - len(public) + nx.number_connected_components(public),
        "junctions": sum(d >= 3 for _, d in public.degree),
        "bridges": sum(1 for _ in nx.bridges(public)),
    }


def check_mandatory(required, graphs, kinds, issues):
    reachable = defaultdict(set)
    for wait in sorted(required):
        if wait not in kinds["hall"]:
            issues.append("missing_mandatory_hall:" + wait)
            continue
        for k, graph in graphs.items():
            blocked = [v for v in graph.graph if v == wait or isinstance(v, tuple) and v[0] == wait]
            without = nx.restricted_view(graph.graph, blocked, [])
            if (None, k) in without:
                reachable[wait].update(nx.descendants(without, (None, k)))
    return reachable


def local_candidates(goal, ids, rooms):
    return [key for key in ids if rooms[key]["group"] == rooms[goal]["group"]] or ids


def extended_routes(rooms, kinds, graph, goal, wait, trips, issues):
    start = graph.origin

    def closest(keys, left, right):
        if keys:
            return min(keys, key=lambda k: graph.cost(k, left) + graph.cost(k, right))

    def append(name, journey):
        stops = [k for k in journey if k]
        leg = graph.itinerary(stops, goal)
        if leg:
            trips[name].append(leg)
        else:
            issues.append(name + "_incomplete:" + goal)

    register = closest(kinds["registration"], start, wait)
    pickup = closest(kinds["pharmacy_counter"], goal, start)
    tests = local_candidates(goal, kinds["examination"] + kinds["imaging"], rooms)
    exam = closest(tests, goal, pickup or register or start)
    if register and pickup:
        append("extended", [start, register, wait, goal, pickup, start])
        if exam:
            append("exam", [start, register, wait, goal, exam, pickup, start])
    # Billing is a second stop at the registration counter, not another invented space.
    guide = closest(kinds["service"], start, register or wait)
    local = [k for k in kinds["triage"] if rooms[k]["group"] == rooms[goal]["group"]]
    triage = closest(local, wait, goal)
    append("full", [start, guide, register, wait, triage, goal, exam, register, pickup, start])


def patients(project, rooms, kinds, visitors, origins, trips, issues):
    for key, row in rooms.items():
        if row["kind"] in PUBLIC | {"service", "lobby", "vestibule"} and not best_path(visitors, key):
            issues.append("patient_unreachable:" + key)
    for k, g in visitors.items():
        r = origins[k]
        r.update(served=[], eligible=[])
        if r["first"] not in g.search(k)[0]:
            issues.append("first_unreachable:" + k)
        for label in r["groups"]:
            if not any(rooms[t]["group"] == label for t in g.search(k)[0].keys() & rooms.keys()):
                issues.append("entry_assignment:" + k + "/" + label)

    units = project.get("waiting_units", [])
    assigned = defaultdict(list)
    for unit in units:
        if unit["hall"] not in kinds["hall"]:
            issues.append("missing_hall:" + unit["hall"])
            continue
        for k in unit["serves"]:
            assigned[k].append(unit["hall"])
    mandatory = set(project.get("joint_program", {}).get("mandatory_halls", ()))
    bypass = check_mandatory(mandatory, visitors, kinds, issues)

    for goal in kinds["consultation"]:
        group = rooms[goal]["group"]
        node = goal.split(":")[1] if goal.startswith("brief:") else goal
        halls = local_candidates(goal, kinds["hall"], rooms)
        if units:
            halls = assigned[node]
            if len(halls) != 1:
                issues.append("waiting_assignment:" + goal)
                continue
        designated = [k for k in visitors if group in origins[k]["groups"]]
        fallback = [k for k in visitors if not origins[k]["groups"] and origins[k]["role"] == "patient"]
        options = []
        for key in designated or fallback:
            graph = visitors[key]
            costs = graph.search(key)[0]
            choices = []
            if goal in costs:
                for h in halls:
                    if h in costs:
                        leg = graph.cost(h, goal)
                        if leg < float("inf"):
                            choices.append((costs[h] + leg + costs[goal], key, h))
            if choices:
                options.extend(choices)
                origins[key]["eligible"].append(goal)
            elif designated:
                issues.append("entry_assignment:" + key + "/" + goal)
        if not options:
            issues.append("journey_incomplete:" + goal)
            continue
        _, source, wait = min(options)
        if goal in bypass.get(wait, ()):
            issues.append("bypass:" + wait + "/" + goal)
        graph = visitors[source]
        origins[source]["served"].append(goal)
        trips["patient"].append(graph.itinerary([source, wait, goal, source], goal))
        extended_routes(rooms, kinds, graph, goal, wait, trips, issues)
    used = Counter(t["stops"][1] for t in trips["patient"])
    for h in sorted(mandatory - used.keys()):
        issues.append("unserved_hall:" + h)
    return sum(used[h] for h in mandatory)


def tours(project, rooms, doors, items, origins, issues):
    networks = build_networks(project, rooms, doors, items, origins)
    kinds = defaultdict(list)
    for k, row in rooms.items():
        kinds[row["kind"]].append(k)
    trips = {
        "patient": [],
        "extended": [],
        "exam": [],
        "full": [],
        "staff": [],
        "logistics": [],
        "clean": [],
        "waste": [],
        "station": [],
    }
    visitors = networks["patient"]
    metrics = public_network(visitors)
    metrics["mandatory_count"] = patients(project, rooms, kinds, visitors, origins, trips, issues)
    workforce(rooms, kinds, networks, trips, issues)
    metrics.update(statistics(rooms, trips))
    for role in ["staff", "logistics", "waste"]:
        metrics["shared_" + role + "_entry"] = bool(trips[role]) and not any(
            e["role"] == role for e in origins.values()
        )
    return metrics, trips
