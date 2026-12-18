"""Read service destinations, work points and overlap from the submitted drawing."""

from collections import Counter, defaultdict
from math import log
from statistics import mean, median

import networkx as nx
import shapely as sh

from tools.layout10.routes import midpoint
from tools.layout10.search import alignment
from tools.layout11.structure import profile

from .review_routes import CIRCULATION, TRANSIT


def prior_differences(metrics, rooms, doors):
    """Use only dimensionless measured features with at least five training plans."""
    from .priors import load

    refs = load()
    n = metrics["rooms"]
    band = "1-29" if n < 30 else "30-60" if n <= 60 else "61-149" if n < 150 else "150+"
    pool = refs["sizes"][band]
    differences = {}

    def compare(label, value, quartiles, support):
        if not quartiles or support < 5 or value <= 0 or quartiles[0] <= 0:
            return
        lo, _, hi = quartiles
        excess = abs(log(value / max(lo, min(hi, value))))
        differences[label] = {
            "value": round(value, 5),
            "quartiles": quartiles,
            "plans": support,
            "delta": round(excess, 5),
        }

    for label in ("hull_fill", "public_area"):
        compare(label, metrics[label], pool["features"][label], len(pool["ids"]))
    depths = defaultdict(list)
    for d in doors:
        a, b = d["spaces"]
        if b not in rooms or rooms[b]["kind"] not in TRANSIT or d["kind"] == "window":
            continue
        if rooms[a]["kind"] in TRANSIT or d["role"] != "all":
            continue
        x, y, u, v = rooms[a]["clear"]
        p, q = d["segment"]
        depths[a].append((u - x) / (v - y) if p[0] == q[0] else (v - y) / (u - x))
    ratios = defaultdict(list)
    for key, numbers in depths.items():
        ratios[rooms[key]["kind"]].append(median(numbers))
    for kind, values in ratios.items():
        pri = refs["rooms"].get(kind)
        if pri:
            compare(kind + ".aspect", median(values), pri["quartiles"]["aspect"], pri["support"]["aspect"][1])
    return differences


def floor_use(rooms, plan):
    # Keep the old profile of wall runs, ignoring room labels and rigid transformations.
    rows = [r | {"kind": "corridor"} if r["kind"] in CIRCULATION else r for r in rooms.values()]
    profile_doors = []
    for d in plan["doors"]:
        a, b = d["spaces"]
        if b in rooms and not {rooms[a]["kind"], rooms[b]["kind"]} & TRANSIT:
            continue
        profile_doors.append(d)
    measured = profile({"rooms": rows, "doors": profile_doors})
    result = {k: v for k, v in measured.items() if k not in {"centers", "branch_loads", "relative_distances"}}
    result.update(alignment(rows))
    exposed = {w["spaces"][0] for w in plan["walls"] if len(w["spaces"]) == 1 and w["length"] >= 1.8}
    result["exposed"] = sum(rooms[k]["kind"] == "consultation" for k in exposed)
    sizes = Counter(round(r["net"], 2) for r in rooms.values() if r["kind"] not in TRANSIT)
    occupied = sum(sizes.values())
    result["area_15_18"] = sizes[15] + sizes[18]
    result["area_15_18_share"] = round(result["area_15_18"] / occupied, 6) if occupied else None
    result["areas"] = len(sizes)
    result["public_area"] = round(
        sum(r["net"] for r in rooms.values() if r["kind"] in TRANSIT) / sum(r["net"] for r in rooms.values()),
        6,
    )
    return result


def lobby_access(rooms, items, doors, public, entries, fixtures):
    main = next(k for k, r in entries.items() if r["primary"] and r["role"] == "patient")
    e = entries[main]
    first = e["first"]
    options = {first}
    if e["kind"] == "vestibule":
        options |= set(public[first])
    options = {k for k in options if rooms[k]["kind"] == "lobby"}
    lobby = max(sorted(options), key=lambda k: rooms[k]["net"], default=None)
    services = set()
    demanded = {r["kind"] for r in rooms.values()} & {"registration", "pharmacy_counter"}
    for d in doors:
        a, b = d["spaces"]
        if (
            d["kind"] == "window"
            and d["role"] in ("patient", "all")
            and b == lobby
            and rooms[a]["kind"] in demanded
        ):
            services.add(rooms[a]["kind"])
    info = [f for f in items if f["room_id"] == lobby and f["kind"] in ("information", "kiosk")]
    short = 0
    cores = 0
    links = 0
    if lobby:
        x, y, u, v = rooms[lobby]["clear"]
        short = min(u - x, v - y)
        cores = sum(rooms[k]["kind"] == "vertical_core" for k in public[lobby])
        links = sum(rooms[k]["kind"] in {"corridor", "hall"} for k in public[lobby])
    first_door = next(d for d in doors if d["id"] == e["door"])
    centre = midpoint(*first_door["segment"])
    distance = min((sh.box(*f["box"]).distance(sh.Point(centre)) for f in info), default=None)
    return {
        "main_first": e["kind"],
        "main_id": main,
        "entries": len(entries),
        "patient_entries": sum(ent["role"] == "patient" for ent in entries.values()),
        "lobby_id": lobby,
        "lobby_short": round(short, 4),
        "lobby_links": links,
        "lobby_services": len(services),
        "lobby_cores": cores,
        "lobby_info": len(info),
        "lobby_seats": fixtures[lobby]["seat"],
        "info_from_door_m": round(distance, 3) if distance is not None else None,
        "lobby_usable": bool(lobby and short >= 4 and info and services >= demanded and links),
    }


def crossings(trips, rooms):
    def lines(role):
        return sh.union_all([sh.LineString(t["points"]) for t in trips[role] if len(t["points"]) > 1])

    clean, waste = lines("clean"), lines("waste")
    shared = sorted(
        {k for t in trips["clean"] for k in t["rooms"]} & {k for t in trips["waste"] for k in t["rooms"]}
    )
    overlaps = round((clean & waste).length, 5) if not clean.is_empty and not waste.is_empty else None
    return {
        "clean_soiled_overlap_m": overlaps,
        "clean_soiled_spaces": shared,
        "waste_public": sum(
            any(rooms[k]["kind"] in {"lobby", "hall"} for k in t["rooms"]) for t in trips["waste"]
        ),
        "staff_lobby": sum(any(rooms[k]["kind"] == "lobby" for k in t["rooms"]) for t in trips["staff"]),
        "clean_soiled_common_entry": bool(
            {t["stops"][0] for t in trips["clean"]} & {t["stops"][-1] for t in trips["waste"]}
        ),
    }


def quality(case, plan, rooms, metrics, routes, entries):
    doors = plan["doors"]
    items = plan["furniture"]
    fixtures = defaultdict(Counter)
    for f in items:
        fixtures[f["room_id"]][f["kind"]] += 1
    public = nx.Graph()
    public.add_nodes_from(rooms)
    stations = {k for k, row in rooms.items() if row["kind"] in {"nurse_station", "triage"}}
    open_stations = set()
    windows = set()
    for d in doors:
        a, b = d["spaces"]
        if d["role"] not in {"patient", "all"} or b not in rooms:
            continue
        if d["kind"] == "window":
            windows.add(a)
            continue
        public.add_edge(a, b)
        for k, t in ((a, b), (b, a)):
            if (
                k in stations
                and d["kind"] == "open"
                and rooms[t]["kind"] == "hall"
                and fixtures[k]["desk"]
                and fixtures[k]["chair"]
                and rooms[k]["group"] == rooms[t]["group"]
            ):
                open_stations.add(k)
    missing_windows = [
        k for k, r in rooms.items() if r["kind"] in {"registration", "pharmacy_counter"} and k not in windows
    ]
    missing = []
    needed = {
        "consultation": ({"desk"}, {"chair"}),
        "triage": ({"desk"}, {"chair"}),
        "nurse_station": ({"desk"}, {"chair"}),
        "toilet": ({"fixture"}, {"basin"}),
        "registration": ({"counter"},),
        "pharmacy_counter": ({"counter"},),
        "examination": ({"equipment", "bed"},),
        "treatment": ({"equipment", "bed"},),
        "imaging": ({"equipment"}, {"console"}),
        "vertical_core": ({"stair", "lift"},),
    }
    for k, r in rooms.items():
        if any(not (group & fixtures[k].keys()) for group in needed.get(r["kind"], ())):
            missing.append(k)
    direct = same = 0
    for t in routes["patient"]:
        _, wait, goal, _ = t["stops"]
        direct += int(wait in public[goal])
        same += int(
            wait in public[goal]
            or any(rooms[k]["kind"] in TRANSIT for k in set(public[goal]) & set(public[wait]))
        )
    metrics.update(floor_use(rooms, plan))
    metrics.update(lobby_access(rooms, items, doors, public, entries, fixtures))
    metrics.update(crossings(routes, rooms))
    metrics.update(
        stations=len(stations),
        open_stations=len(open_stations),
        same_wait=same,
        direct_wait=direct,
        unverified_fixtures=missing,
        closed_stations=sorted(stations - open_stations),
        missing_windows=missing_windows,
        back_corridors=sum(r.get("zone") == "back" for r in rooms.values()),
    )
    prior = prior_differences(metrics, rooms, doors) if case.get("brief", {}).get("use_priors") else {}
    metrics["prior_gap"] = round(mean(r["delta"] for r in prior.values()), 6) if prior else None
    return prior
