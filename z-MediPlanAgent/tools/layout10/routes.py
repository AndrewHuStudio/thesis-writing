"""Role-specific paths through rectangular transit spaces and actual opening midpoints."""

from collections import Counter, defaultdict
from itertools import combinations, groupby, pairwise
from math import dist
from statistics import median

import networkx as nx
from shapely import LineString, box, union_all

from tools.layout07.districts import PUBLIC
from tools.layout07.network import DELIVERY
from tools.layout_geometry.routes import visible_path

TRANSIT = {"corridor", "hall"}
COUNTERS = {"registration", "pharmacy_counter"}
ACCESS = {
    "patient": {"patient", "all"},
    "staff": {"staff", "all"},
    "logistics": {"logistics", "staff", "all"},
}
ENTRY = {"topology:lobby:1": "patient", "topology:team:1": "staff", "topology:supply:1": "logistics"}


def midpoint(p, q):
    return ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)


def step_in(row, door):
    """Step away from the wall face before turning. Distances are not a clearance certificate."""
    x, y = midpoint(*door["segment"])
    a, b, c, d = row["clear"]
    reach = min(0.32, (c - a) / 2, (d - b) / 2)
    if door["segment"][0][0] == door["segment"][1][0]:
        return (a + reach if x < (a + c) / 2 else c - reach, y)
    return (x, b + reach if y < (b + d) / 2 else d - reach)


class Aisles:
    """Point paths when the leaves are held open. No claim of body clearance."""

    def __init__(self, rooms, furniture, doors):
        self.rooms = rooms
        self.objects = defaultdict(list)
        self.floor = {}
        self.cache = {}
        for f in furniture:
            a, b, x, y = f["box"]
            self.objects[f["room_id"]].append((a - 0.01, b - 0.01, x + 0.01, y + 0.01))
        for door in doors:
            owner = door["spaces"][0]
            lines = [(leaf["hinge"], leaf["tip"]) for leaf in door.get("leaves", [])]
            lines.extend(panel["panel"] for panel in door.get("sliders", []))
            for (a, b), (x, y) in lines:
                self.objects[owner].append(
                    (min(a, x) - 0.025, min(b, y) - 0.025, max(a, x) + 0.025, max(b, y) + 0.025)
                )

    def obstructed(self, key, p, q):
        if key not in self.objects or p == q:
            return False
        for a, b, x, y in self.objects[key]:
            if min(p[0], q[0]) > x or max(p[0], q[0]) < a or min(p[1], q[1]) > y or max(p[1], q[1]) < b:
                continue
            if box(a, b, x, y).intersects(LineString([p, q])):
                return True
        return False

    def leg(self, key, p, q):
        if key not in self.objects:
            return [p, q]
        if (key, p, q) not in self.cache:
            route = [p, q]
            if self.obstructed(key, p, q):
                if key not in self.floor:
                    room = box(*self.rooms[key]["clear"])
                    self.floor[key] = room - union_all([box(*b) for b in self.objects[key]])
                route = visible_path(self.floor[key], p, q)
            self.cache[key, p, q] = route
        return self.cache[key, p, q]


class PortalGraph:
    """Each portal has two sides. Non-transit stops can only be sources or sinks."""

    def __init__(self, role, rooms, doors, origin, aisles, banned):
        self.graph = nx.DiGraph()
        self.results = {}
        self.positions = {}
        self.points = {}
        self.origin = origin
        self.aisles = aisles
        self.bends = {}
        self.transit = nx.MultiGraph()
        access = ACCESS[role]
        ends = defaultdict(list)
        windows = set()

        def stop(key, portal, point):
            endpoint = self.positions[portal]
            route = aisles.leg(key, point, endpoint)
            if not route:
                return
            length = sum(dist(a, b) for a, b in pairwise(route))
            self.graph.add_edge((None, key), portal, weight=length)
            self.graph.add_edge(portal, key, weight=length)
            if len(route) > 2:
                self.bends[(None, key), portal] = route[1:-1]
                self.bends[portal, key] = route[-2:0:-1]
            self.positions[key] = self.positions[None, key] = point

        for door in doors:
            k = door["id"]
            a, b = door["spaces"]
            self.points[k] = mid = midpoint(*door["segment"])
            if door["kind"] != "window" and any(
                aisles.obstructed(s, mid, step_in(rooms[s], door)) for s in (a, b) if s in rooms
            ):
                continue
            if b not in rooms:
                if b == origin:
                    self.positions[a, k] = step_in(rooms[a], door)
                    ends[a].append((a, k))
                    stop(b, (a, k), mid)
                continue
            if door["kind"] == "window":
                if role == "patient" and door["role"] in access:
                    counter, aisle = (a, b) if rooms[a]["kind"] in COUNTERS else (b, a)
                    if (
                        rooms[counter]["kind"] in COUNTERS
                        and rooms[aisle]["kind"] in TRANSIT
                        and not aisles.obstructed(aisle, mid, step_in(rooms[aisle], door))
                    ):
                        self.positions[aisle, k] = step_in(rooms[aisle], door)
                        ends[aisle].append((aisle, k))
                        windows.add(counter)
                        stop(counter, (aisle, k), self.positions[aisle, k])
                continue
            if door["role"] not in access:
                continue
            for side in (a, b):
                self.positions[side, k] = step_in(rooms[side], door)
                ends[side].append((side, k))
            self.connect((a, k), (b, k))
            if all(rooms[s]["kind"] in TRANSIT and s not in banned for s in (a, b)):
                self.transit.add_edge(a, b)

        for room_id, nodes in ends.items():
            row = rooms[room_id]
            if row["kind"] in TRANSIT and room_id not in banned:
                self.transit.add_node(room_id)
                for p, q in combinations(nodes, 2):
                    self.connect(p, q)
            if room_id not in windows:
                reserve = row.get("approach", row["clear"])
                center = midpoint(reserve[:2], reserve[2:])
                for portal in nodes:
                    stop(room_id, portal, center)

    def connect(self, a, b):
        p, q = self.positions[a], self.positions[b]
        route = self.aisles.leg(a[0], p, q) if a[0] == b[0] else [p, q]
        if not route:
            return
        if len(route) > 2:
            self.bends[a, b] = route[1:-1]
            self.bends[b, a] = route[-2:0:-1]
        length = sum(dist(s, t) for s, t in pairwise(route))
        self.graph.add_edge(a, b, weight=length)
        self.graph.add_edge(b, a, weight=length)

    def search(self, start):
        if start not in self.results:
            source = (None, start)
            if source not in self.graph:
                return {}, {}
            self.results[start] = nx.single_source_dijkstra(self.graph, source)
        return self.results[start]

    def cost(self, a, b):
        # Every traversable portal is bidirectional. Reuse the reverse leg where possible.
        if b in self.results:
            a, b = b, a
        return self.search(a)[0].get(b, float("inf"))

    def itinerary(self, stops, target):
        length = sum(self.cost(a, b) for a, b in pairwise(stops))
        if not length < float("inf"):
            return None
        points, route, doors = [], [], []
        for a, b in pairwise(stops):
            reverse = a not in self.results
            nodes = self.search(b)[1][a] if reverse else self.search(a)[1][b]
            polyline, passed, portals = [self.positions[nodes[0]]], [], []
            for i, (left, right) in enumerate(pairwise(nodes)):
                polyline.extend(self.bends.get((left, right), ()))
                if i < len(nodes) - 2:
                    room, opening = right
                    passed.append(room)
                    if i and room != left[0]:
                        polyline.append(self.points[opening])
                        portals.append(opening)
                polyline.append(self.positions[right])
            points.extend(polyline[::-1] if reverse else polyline)
            route.extend(passed[::-1] if reverse else passed)
            doors.extend(portals[::-1] if reverse else portals)
        return {
            "target": target,
            "length_m": round(length, 4),
            "rooms": [r for r, _ in groupby(route)],
            "doors": doors,
            "points": [list(x) for x, _ in groupby(points)],
            "stops": stops,
        }


def patient_trips(graph, rows, project, issues):
    by_type = defaultdict(list)
    for k, row in rows.items():
        by_type[row["kind"]].append(k)
    start = graph.origin
    costs = graph.search(start)[0]
    for k, row in rows.items():
        if row["kind"] in PUBLIC and k not in costs:
            issues.append("patient_unreachable:" + k)
    cases = {"patient": [], "extended": [], "exam": []}
    units = project.get("waiting_units", ())
    assigned = defaultdict(list)
    mandatory = set(project.get("joint_program", {}).get("mandatory_halls", ()))
    reachable = {}
    for unit in units:
        hall = unit["hall"]
        if hall not in by_type["hall"]:
            issues.append("missing_hall:" + hall)
            continue
        for key in unit["serves"]:
            assigned[key].append(hall)
    for hall in sorted(mandatory):
        if hall not in by_type["hall"]:
            issues.append("missing_mandatory_hall:" + hall)
            continue
        # Remove both the stop and the room-side portals. Test reachability independently
        # from the trip that deliberately calls at the designated waiting hall.
        blocked = [n for n in graph.graph if n == hall or (isinstance(n, tuple) and n[0] == hall)]
        reduced = nx.restricted_view(graph.graph, blocked, [])
        source = (None, start)
        reachable[hall] = nx.descendants(reduced, source) if source in reduced else set()

    def local(keys, goal):
        matched = [k for k in keys if rows[k]["group"] == rows[goal]["group"]]
        return matched or keys

    for clinic in by_type["consultation"]:
        halls = local(by_type["hall"], clinic)
        if units:
            node = clinic.split(":")[1] if clinic.startswith("brief:") else clinic
            halls = assigned[node]
            if len(halls) != 1:
                issues.append("waiting_assignment:" + clinic)
                continue
        if not halls:
            issues.append("waiting_missing:" + clinic)
            continue
        wait = min(halls, key=lambda h: graph.cost(start, h) + graph.cost(h, clinic))
        if clinic in reachable.get(wait, ()):
            issues.append("bypass:" + wait + "/" + clinic)
        basic = [start, wait, clinic, start]
        trip = graph.itinerary(basic, clinic)
        if not trip:
            issues.append("journey_incomplete:" + clinic)
            continue
        cases["patient"].append(trip)
        if not by_type["registration"] or not by_type["pharmacy_counter"]:
            continue
        register = min(by_type["registration"], key=lambda r: graph.cost(start, r) + graph.cost(r, wait))
        pickup = min(by_type["pharmacy_counter"], key=lambda p: graph.cost(start, p) + graph.cost(p, clinic))
        full = [start, register, wait, clinic, pickup, start]
        trip = graph.itinerary(full, clinic)
        if not trip:
            issues.append("extended_incomplete:" + clinic)
            continue
        cases["extended"].append(trip)
        tests = local(by_type["examination"] + by_type["imaging"], clinic)
        if tests:
            exam = min(tests, key=lambda e: graph.cost(pickup, e) + graph.cost(e, clinic))
            if trip := graph.itinerary(full[:4] + [exam, pickup, start], clinic):
                cases["exam"].append(trip)
            else:
                issues.append("exam_incomplete:" + clinic)
    counts = Counter(trip["stops"][1] for trip in cases["patient"])
    for hall in sorted(mandatory - counts.keys()):
        issues.append("unserved_hall:" + hall)
    return cases, sum(counts[h] for h in mandatory)


def transit_metrics(graph):
    g = graph.transit
    if graph.origin not in graph.results:
        return {"cycles": 0, "junctions": 0, "bridges": 0}
    reached = graph.search(graph.origin)[0]
    public = g.subgraph(set(g) & set(reached))
    cycles = public.number_of_edges() - len(public) + nx.number_connected_components(public)
    return {
        "cycles": cycles,
        "junctions": sum(d >= 3 for _, d in public.degree),
        "bridges": sum(1 for _ in nx.bridges(public)),
    }


def paths_by_role(project, rooms, doors, issues, furniture):
    entries = {d["spaces"][1] for d in doors if d["spaces"][1] not in rooms}
    origins = {ENTRY[k]: k for k in entries}
    if "patient" not in origins:
        issues.append("missing_patient_entrance")
    lobby = origins.get("patient")
    employee = origins.get("staff", lobby)
    supply = origins.get("logistics", employee)
    aisles = Aisles(rooms, furniture, doors)
    banned = set(project.get("prohibited_transit", ()))
    public = PortalGraph("patient", rooms, doors, lobby, aisles, banned)
    records, mandatory_count = patient_trips(public, rooms, project, issues)
    measures = transit_metrics(public)
    measures["mandatory_count"] = mandatory_count
    records.update(staff=[], logistics=[])
    for role, origin in (("staff", employee), ("logistics", supply)):
        graph = PortalGraph(role, rooms, doors, origin, aisles, banned)
        for k, row in rooms.items():
            kind = row["kind"]
            if (kind in DELIVERY) != (role == "logistics"):
                continue
            trip = graph.itinerary([origin, k], k)
            if not trip:
                issues.append(role + "_unreachable:" + k)
            elif kind not in TRANSIT:
                records[role].append(trip)
    return records, measures


def statistics(rooms, records):
    metrics = {}
    for kind, rows in records.items():
        prefix = kind if kind != "logistics" else "delivery"
        lengths = [r["length_m"] for r in rows]
        metrics[prefix + "_m"] = round(median(lengths), 4) if lengths else None
        metrics[prefix + "_max_m"] = max(lengths, default=None)
        metrics[prefix + "_count"] = len(lengths)
    for role, prefix in (("staff", "staff"), ("logistics", "delivery")):
        paths = records[role]
        ratios = [t["length_m"] / gap for t in paths if (gap := dist(t["points"][0], t["points"][-1])) > 1e-6]
        metrics[prefix + "_detour"] = round(median(ratios), 4) if ratios else None
        metrics[prefix + "_wait"] = sum(any(rooms[r]["kind"] == "hall" for r in t["rooms"]) for t in paths)

    def used(rows, field):
        return {k for row in rows for k in row[field]}

    core = records["patient"]
    delivery = records["logistics"]
    clean = [t for t in delivery if rooms[t["target"]]["kind"] == "sterile_supply"]
    soiled = [t for t in delivery if rooms[t["target"]]["kind"] == "waste_handling"]
    common = used(core, "rooms") & used(records["staff"], "rooms")
    metrics.update(
        shared_staff_doors=len(used(core, "doors") & used(records["staff"], "doors")),
        shared_staff_corridors=sum(rooms[k]["kind"] == "corridor" for k in common),
        shared_delivery_doors=len(used(core, "doors") & used(delivery, "doors")),
        clean_soiled_doors=len(used(clean, "doors") & used(soiled, "doors")),
        clean_soiled_corridors=len(used(clean, "rooms") & used(soiled, "rooms")),
    )
    return metrics
