"""Room witnesses, activity-space and outdoor measures for 02E. Coordinates in metres."""
from copy import deepcopy
from itertools import combinations
from math import dist
from statistics import mean

from shapely import box, LineString, Point, union_all

from experiments.layout02d_use import dual_room, probe
from experiments.layout_evidence import shape
from tools.layout_geometry.routes import clear_path


def station(witness, room):
    """Horizontal openings. A wall-mounted basin between the two activity rectangles."""
    if witness is None:
        return None
    x, y, u, v = room.bounds
    lane, bed, desk = (box(*witness[k]) for k in ("lane", "bed", "desk"))
    if abs(lane.bounds[3]-lane.bounds[1]-(v-y)) > 1e-6:
        return None
    mid = (bed.bounds[3]+desk.bounds[1])/2
    if bed.centroid.x > lane.centroid.x:
        basin = box(u-.45, mid-.3, u, mid+.3)
        service = box(lane.bounds[2], mid-.4, u-.45, mid+.4)
    else:
        basin = box(x, mid-.3, x+.45, mid+.3)
        service = box(x+.45, mid-.4, lane.bounds[0], mid+.4)
    zones = [lane, bed, desk, basin, service]
    if service.area < .80*.80-1e-6 or not all(room.buffer(1e-7).covers(g) for g in zones):
        return None
    if any((a & b).area > 1e-7 for a, b in combinations(zones, 2)):
        return None
    return witness | dict(basin=basin.bounds, washing=service.bounds)


def fit_rooms(layout, types, move):
    rooms = {s["id"]: shape(s) for s in layout["spaces"]}
    new = deepcopy(layout)
    result = {}
    for k, kind in types.items():
        if kind != "consultation":
            continue
        doors = [d for d in new["openings"] if k in (d["to_id"], d["from_id"])]
        trial = station(dual_room(rooms[k], doors, rooms, k, move), rooms[k])
        result[k] = trial
        if trial and move:
            for d in doors:
                d["segment"] = trial["openings"][d["id"]]
    return new, result


def reach(room, traces):
    """Area in a 1.2 m band and maximum sampled distance to a route, on a 0.25 m mesh."""
    import numpy as np
    from shapely import contains_xy, points, distance
    if not traces:
        return dict(covered=0, distance=None)
    path = union_all([LineString(v) if len(v)>1 else Point(v[0]) for v in traces])
    x,y,a,b = room.bounds
    xx,yy = np.meshgrid(np.arange(x+.125,a,.25), np.arange(y+.125,b,.25))
    inside = contains_xy(room, xx, yy)
    depths = distance(points(xx[inside], yy[inside]), path)
    return dict(covered=(path.buffer(.6) & room).area, distance=float(depths.max()))


def network_use(layout, audit):
    """Check each through-space with the two real door segments and a clear centre path."""
    rooms = {s["id"]: shape(s) for s in layout["spaces"]}
    kinds = {s["id"]: s["type"] for s in audit["spaces"]}
    doors = {d["id"]: d for d in audit["openings"]}
    outside = {d["from_id"]: d for d in audit["openings"] if d["to_id"] is None}
    traces = {k:[] for k,v in kinds.items() if v=="corridor"}
    approaches, blocked, legs = [], [], []
    for route in audit["circulation"]:
        total = 0
        external = 0
        for part in route["parts"]:
            k = part["space_id"]
            first = doors.get(part["from_opening_id"])
            last = doors.get(part["to_opening_id"])
            if k in outside and (not first or not last):
                first = first or outside[k]
                last = last or outside[k]
                external = outside[k]["approach"]["length_m"]
            if not (first and last):
                total += part["length_m"]
                continue
            verified = clear_path(rooms[k],first["segment_m"],last["segment_m"],1.2)
            if not verified:
                blocked.append([route["flow_id"], k])
                continue
            line = [first["midpoint_m"],*verified,last["midpoint_m"]]
            total += LineString(line).length
            if k in traces:
                traces[k].append(line)
                legs.append(dict(space=k, kind=route["kind"], flow=route["flow_id"], points=line))
        approaches.append(dict(kind=route["kind"], flow=route["flow_id"], outdoor=external,
                               length=total+external, route=route["route"]))
    if blocked:
        approaches = []
    observed = {k:reach(rooms[k],v) for k,v in traces.items()}
    return dict(segments=legs, service=observed, routes=approaches, blocked=blocked)


def evidence(layout, audit):
    info = {s["id"]:s["type"] for s in audit["spaces"]}
    _, raw = fit_rooms(layout,info,False)
    _, shifted = fit_rooms(layout,info,True)
    _, original = probe(layout,audit)
    use = network_use(layout,audit)
    area = union_all([shape(s) for s in layout["spaces"]])
    ledger = {s["id"]:s["area_deviation_m2"] for s in audit["spaces"] if "area_deviation_m2" in s}
    exams = [s for s in layout["spaces"] if info[s["id"]]=="consultation"]
    walls = [(shape(s).boundary & area.boundary).length for s in exams]
    stats = dict(E=sum(abs(v) for v in ledger.values()), corridor_E=sum(abs(v) for k,v in ledger.items()
                 if info[k]=="corridor"), fit=sum(map(bool,raw.values())), possible=sum(map(bool,shifted.values())),
                 facade=sum(v>.5 for v in walls), external_lengths=walls,
                 open_void=area.convex_hull.area-area.area,
                 perimeter=area.length, blocked=len(use["blocked"]),
                 seats=sum(len(w["seats"]) for w in original["waiting"].values()),
                 band=sum(v["covered"] for v in use["service"].values()),
                 far=max((v["distance"] or 0) for v in use["service"].values()))
    from shapely import Polygon
    stats["open_void"] -= sum(Polygon(v).area for v in area.interiors)
    if use["routes"]:
        for kind in ("patient","staff"):
            rows = [v for v in use["routes"] if v["kind"]==kind]
            stats[kind+"_site"] = mean(v["length"] for v in rows)
            stats[kind+"_outside"] = mean(v["outdoor"] for v in rows)
            stats[kind+"_n"] = sum(v["outdoor"]>0 for v in rows)
        stats["exit_site"] = next((v["length"] for v in use["routes"] if v["flow"]=="W_exit"), None)
    return stats, dict(rooms=raw, waiting=original["waiting"], corridors=use, deviation=ledger)
