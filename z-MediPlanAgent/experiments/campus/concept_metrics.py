"""Reconstruct arrival, room and group metrics from actual (not projected) openings."""

from itertools import combinations
from math import dist
from statistics import median
import networkx as nx
from shapely import box, union_all
from . import concept_cases
from layout_engine.validation import measure
from layout_engine.clinical_access import role
from layout_engine.floor_concept import failures
from layout_engine.patient_access import destinations


def centre(rect):
    return [(rect[i] + rect[i + 2]) / 2 for i in range(2)]


def routes(p, plan, check):
    """Straight indoor segments to wall landings via room centre, matching building_review."""
    out = {}
    for trip in p["trips"]:
        who = role(trip["role"])
        doors = {}
        for d in plan["doors"]:
            if who not in d["roles"] or d["id"] not in check["verified"]:
                continue
            b = "$" + d["b"] if d["kind"] == "window" else d["b"]
            doors[frozenset((d["a"], b))] = d
        points, ids = [], []
        for path in check["legs"][trip["id"]]:
            for a, b in zip(path, path[1:]):
                door = doors[frozenset((a, b))]
                ids.append(door["id"])
                i = door["axis"]

                def landing(k):
                    xy = list(door["point"])
                    xy[i] += 0.4 if plan["boxes"][k][i] == xy[i] else -0.4
                    return xy

                if a in plan["boxes"]:
                    points.append(landing(a))
                points.append(door["point"])
                if b in plan["boxes"]:
                    points.extend((landing(b), centre(plan["boxes"][b])))
        out[trip["id"]] = dict(
            role=who,
            points=points,
            cuts=ids,
            legs=check["legs"][trip["id"]],
            length=round(sum(dist(a, b) for a, b in zip(points, points[1:])), 1),
        )
    return out


def summary(intent, plan, concept=None):
    p = concept_cases.frozen("M")
    g = intent["graph"]
    check = measure(p, intent, plan)
    if concept:
        check["errors"].extend(failures(concept, plan, g))
    assert not check["errors"], check["errors"]
    assert len(p["rooms"]) == 88 and destinations(p) <= check["levels"]["patient@main"].keys()
    required = {e["id"] for e in g["relations"] if e["level"] == "must"}
    assert required <= set(check["verified"])
    shapes = {k: box(*r) for k, r in plan["boxes"].items()}
    shell = union_all(list(shapes.values()))
    wings, public, rooms = {}, {}, {}
    for k, r in plan["boxes"].items():
        node = g["nodes"][k]
        short, long = sorted(round(r[i + 2] - r[i] - 0.2, 2) for i in range(2))
        stats = dict(short=short, long=long, ratio=round(long / short, 3), area=round(check["areas"][k], 2))
        if k in p["rooms"]:
            stats["excess"] = round(check["areas"][k] - p["rooms"][k]["area"], 3)
            rooms[k] = stats
        if node["group"] in ("public", "back"):
            public[k] = stats
        else:
            wings.setdefault(node["group"], []).append(shapes[k])
    units = {k: union_all(v) for k, v in wings.items()}
    groups = {
        k: dict(
            area=round(q.area, 2),
            bounds=q.bounds,
            fill=round(q.area / q.envelope.area, 4),
            perimeter=round(q.length, 2),
        )
        for k, q in units.items()
    }
    adjacent = sorted(
        f"{a}/{b}"
        for a, b in combinations(sorted(units), 2)
        if units[a].boundary.intersection(units[b].boundary).length >= 1.2 - 1e-6
    )
    levels = check["levels"]["patient@main"]
    public_edges = sorted("/".join(e) for e in check["public"])
    trips = routes(p, plan, check)
    assert len(trips) == len(p["trips"]) == 15
    shared = sorted(
        {k for path in trips["T11"]["legs"] for k in path} & {k for path in trips["T12"]["legs"] for k in path}
    )
    via = {k for k, n in g["nodes"].items() if n.get("transit")}
    bypass = {}
    for who, gate in (("patient", "@main"), ("staff", "@staff")):
        net = nx.Graph(check["access"][who])
        bypass[who] = []
        for u, count in zip("BCDE", [5, 4, 4, 3]):
            for i in range(2, count + 2):
                room = f"{u}{i:02}"
                reduced = net.subgraph((via - {u + "01"}) | {gate, room})
                if gate in reduced and room in reduced and nx.has_path(reduced, gate, room):
                    bypass[who].append(room)
    return dict(
        plan_id=check["plan_id"],
        footprint=check["footprint"],
        net=check["net"],
        perimeter=round(shell.length, 2),
        fill=round(shell.area / shell.envelope.area, 3),
        bounds=shell.bounds,
        public=public,
        connections=public_edges,
        departments=groups,
        common=adjacent,
        courts=plan["courts"],
        posts=check["posts"],
        rooms=rooms,
        depth=levels,
        bypass=bypass,
        itineraries=trips,
        shared=shared,
        min_excess=min(x["excess"] for x in rooms.values()),
        room_aspect=round(median(x["ratio"] for x in rooms.values()), 3),
        worst=max(rooms, key=lambda k: rooms[k]["ratio"]),
        mandatory=len(required),
        gates={d["b"]: d["point"] for d in plan["doors"] if d["kind"] == "interface"},
    )


def contrast(a, b):
    def jaccard(key):
        x, y = set(a[key]), set(b[key])
        return round(len(x ^ y) / max(1, len(x | y)), 3)

    return dict(
        public=jaccard("connections"),
        unit_walls=jaccard("common"),
        hall=round(abs(a["public"]["hall"]["ratio"] - b["public"]["hall"]["ratio"]), 3),
        yard=abs(len(a["courts"]) - len(b["courts"])),
        depth=abs(a["depth"]["D02"] - b["depth"]["D02"]),
        fill=round(abs(a["fill"] - b["fill"]), 3),
        T01=round(abs(a["itineraries"]["T01"]["length"] - b["itineraries"]["T01"]["length"]), 1),
    )
