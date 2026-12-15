"""Ordered journeys measured on actual portals. An extra door may shorten the walk."""

from heapq import heappop, heappush
from itertools import combinations, count
from math import dist
from statistics import median

from shapely import union_all
from tools.layout_design import polygon
from tools.layout_geometry.routes import RouteTracer


class Walking:
    """Dijkstra over (space, incoming opening). Travel via representative points at stops."""

    def __init__(self, rooms, doors):
        self.tracer = RouteTracer(rooms, {d["id"]: d for d in doors})
        self.adj = {k: [] for k in rooms}
        for pair, edges in self.tracer.doors.items():
            a, b = sorted(pair)
            for d in edges:
                if d["width_m"] >= 1.2 - 1e-6:
                    self.adj[a].append((b, d))
                    self.adj[b].append((a, d))
        self.cache = {}

    def leg(self, start, end, permitted):
        key = (start, end, frozenset(permitted))
        if key not in self.cache:
            self.cache[key] = self.shortest(start, end, permitted)
        return self.cache[key]

    def shortest(self, start, end, permitted):
        queue = [(0.0, 0, start, None, [start], [])]
        best = {}
        serial = count(1)
        while queue:
            length, _, room, previous, path, points = heappop(queue)
            if room is None:
                return dict(length_m=round(length, 5), route=path, points=points)
            state = room, previous["id"] if previous else None
            if best.get(state, float("inf")) <= length:
                continue
            best[state] = length
            if room == end:
                part = self.tracer.part(room, previous, None, None)
                if part:
                    heappush(
                        queue,
                        (
                            length + part["length_m"],
                            next(serial),
                            None,
                            None,
                            path,
                            points + part["points_m"][1:],
                        ),
                    )
                continue
            for peer, door in self.adj[room]:
                if peer != end and peer not in permitted or previous is door or peer == start:
                    continue
                if previous:
                    part = self.tracer.part(room, previous, door, 1.2)
                    if not part:
                        continue
                    coords = [previous["midpoint_m"], *part["points_m"], door["midpoint_m"]]
                else:
                    part = self.tracer.part(room, None, door, None)
                    if not part:
                        continue
                    coords = part["points_m"]
                step = sum(dist(a, b) for a, b in zip(coords, coords[1:]))
                heappush(
                    queue,
                    (
                        length + step,
                        next(serial),
                        peer,
                        door,
                        path + [peer],
                        points + list(coords[1:] if points else coords),
                    ),
                )
        return None


def service(layout, result, project):
    report = result["audit"]
    rooms = {s["id"]: polygon(s) for s in layout["spaces"]}
    rows = {s["id"]: s for s in report["spaces"]}
    walk = Walking(rooms, report["openings"])
    banned = set(project.get("prohibited_transit", []))
    entries = report["entrances"]
    permissions = [
        (set(a["entrance_ids"]), set(a["transit_ids"]) - banned, set(a["reached_ids"]))
        for a in entries["assignments"]
    ]
    if not permissions:
        permitted = {k for k, r in rows.items() if r["type"] in ("corridor", "hall", "vestibule")}
        permissions = [(set(entries["valid_exterior_entrance_ids"]), permitted - banned, set(rows))]
    records = []
    units = project.get("waiting_units", [])
    for key in sorted(result["furniture"]):
        halls = (
            [v["hall"] for v in units if rows[key]["room_id"] in v["serves"]]
            if units
            else list(result["waiting"])
        )
        choices = []
        if len(halls) == 1:
            hall = halls[0]
            for origins, allowed, targets in permissions:
                if not {key, hall} <= targets:
                    continue
                for start in sorted(origins):
                    legs = [walk.leg(a, b, allowed) for a, b in [(start, hall), (hall, key), (key, start)]]
                    if all(legs):
                        choices.append(
                            dict(
                                start=start,
                                hall=hall,
                                clinic=key,
                                legs=legs,
                                length_m=sum(s["length_m"] for s in legs),
                            )
                        )
        records.append(
            min(choices, key=lambda r: r["length_m"])
            if choices
            else dict(clinic=key, reason="no_permitted_journey")
        )
    lengths = [r["length_m"] for r in records if "length_m" in r]
    cross = []
    for h, k in combinations(sorted(result["waiting"]), 2):
        walks = [walk.leg(h, k, allowed) for _, allowed, targets in permissions if {h, k} <= targets]
        cross.append(
            dict(halls=[h, k], roundtrip_m=min((p["length_m"] * 2 for p in walks if p), default=None))
        )
    traffic = union_all([rooms[k] for k, v in rows.items() if not v["room_id"]])
    share = traffic.area / union_all(list(rooms.values())).area
    approach = sum(d.get("approach", {}).get("length_m", 0) for d in report["openings"])
    return dict(
        complete=len(lengths),
        requested=len(records),
        records=records,
        cross=cross,
        median_m=median(lengths) if lengths else None,
        longest_m=max(lengths, default=None),
        traffic_share=share,
        exterior_approach_m=approach,
        cross_hall_roundtrip_m=max(
            (p["roundtrip_m"] for p in cross if p["roundtrip_m"] is not None), default=None
        ),
    )


ORDER = ("longest_m", "median_m", "cross_hall_roundtrip_m", "traffic_share", "exterior_approach_m")


def comparison(row):
    data = row["details"].get("service")
    if not data or not row["assessment"]["summary"]["eligible"] or data["complete"] != data["requested"]:
        return None
    return tuple(round(data[k], 3) if data[k] is not None else float("inf") for k in ORDER)


def recommend(rows):
    ranks = {i: rank for i, row in enumerate(rows, 1) if (rank := comparison(row)) is not None}
    if not ranks:
        return None, {}
    selected = min(ranks, key=ranks.get)
    reasons = {}
    for i, rank in ranks.items():
        reasons[i] = next(
            (name for name, a, b in zip(ORDER, ranks[selected], rank) if a < b), "equal_at_precision"
        )
    reasons[selected] = "first_qualified_in_lexicographic_order"
    return selected, reasons
