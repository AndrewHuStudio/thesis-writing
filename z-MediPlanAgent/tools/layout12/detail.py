"""Issue real walls, openings, counters and working sides for an oriented plan."""

from collections import defaultdict
from math import dist

import shapely as sh

from experiments.layout10.clearance import clear
from tools.layout10.doors import STAFF, opening, room_doors
from tools.layout10.walls import junctions, network, solids

from . import VERSION
from .compose import DESK
from .furnish import commons, fit

TRANSIT = {"corridor", "hall", "vestibule", "lobby"}


def midpoint(w):
    return [(x + y) / 2 for x, y in zip(*w["axis"])]


def outside(anchors, rs, walls):
    """Use a reserved head of the patient network and independent service sides."""
    shell = sh.union_all([sh.box(*v["box"]) for v in rs.values()])
    if shell.geom_type != "Polygon":
        raise ValueError("Disconnected volume")
    ring = shell.exterior
    free = [
        w
        for w in walls
        if len(w["spaces"]) == 1
        and w["length"] >= 2.12
        and rs[w["spaces"][0]]["kind"] in TRANSIT
        and ring.covers(sh.LineString(w["axis"]))
    ]
    for anchor in sorted(anchors, key=lambda a: (not a.get("primary"), a["id"])):
        role = anchor["role"]
        back = role in {"waste", "staff", "logistics"}
        first = anchor.get("first")
        if not first and anchor.get("primary"):
            first = "windlock" if "windlock" in rs else "lobby"

        def eligible(w, first=first, back=back):
            room = rs[w["spaces"][0]]
            if room["kind"] in {"vestibule", "lobby"} and first == room["id"]:
                return w["normal"][room["axis"]] == -room["sign"]
            return (
                room["id"] == first
                if first
                else (
                    room.get("zone") == "back"
                    if back
                    else room["id"]
                    in {"circulation:main", "street:east", "street:west", "garden:gallery", "lobby"}
                )
            )

        def cost(w, anchor=anchor):
            mid = midpoint(w)
            delta = sum((x - y) * n for x, y, n in zip(anchor["point"], mid, w["normal"]))
            groups = anchor.get("groups") or []
            near = [
                sh.box(*r["box"]).centroid.distance(sh.Point(mid))
                for r in rs.values()
                if r["kind"] == "hall" and r["group"] in groups
            ]
            return dist(mid, anchor["point"]) + 2 * max(0, delta) + 1.6 * min(near, default=0)

        options = list(filter(eligible, free))
        if not options:
            raise ValueError("No exposed approach for " + anchor["id"])
        w = min(options, key=cost)
        free.remove(w)
        wide = w["length"] >= 2.62
        width = min(2.0, (w["length"] - 0.12) / 2) if wide else 1.65
        yield opening(
            w,
            [w["spaces"][0], anchor["id"]],
            "automatic" if wide else "double",
            (w["length"] - width) / 2,
            width,
            role,
            "E-" + anchor["id"],
        )


def interior(r, wall):
    a, b = r["id"], r["via"]
    if r["kind"] in DESK:
        width = max(1.05, wall["length"] - 1.49)
        return [opening(wall, [a, b], "open", 0.23, width, "all", "D-" + a)]
    if r["kind"] in {"registration", "pharmacy_counter"}:
        return room_doors(r, wall)
    wide = r["kind"] in {
        "treatment",
        "imaging",
        "laboratory",
        "examination",
        "sterile_supply",
        "operating_room",
        "observation",
        "waste_handling",
    }
    length = wall["length"]
    role = "staff" if r["kind"] in STAFF else "all"
    typ, width = ("unequal", 1.65) if wide and length >= 2.22 else ("single", 1.2)
    if r["kind"] == "vertical_core":
        typ, width = "open", min(length - 0.5, 2.4)
    pos = min(0.31, (length - width) / 2)
    return [opening(wall, [a, b], typ, pos, width, role, "D-" + a)]


def backdoors(walls, rs, furniture, doors):
    """Offer a second, controlled portal only where a clinician can actually pass."""
    fixtures = defaultdict(list)
    own = defaultdict(list)
    for f in furniture:
        fixtures[f["room_id"]].append(f)
    for d in doors:
        own[d["spaces"][0]].append(d)
    used = set()
    for w in walls:
        if len(w["spaces"]) != 2 or w["length"] < 2.77:
            continue
        a, b = sorted(w["spaces"], key=lambda k: rs[k].get("zone") == "back")
        if rs[b].get("zone") != "back" or rs[a]["kind"] != "consultation" or a in used:
            continue
        for reverse in [False, True]:
            offset = w["length"] - 1.58 if reverse else 0.38
            d = opening(w, [a, b], "sliding", offset, 1.18, "staff", "B-" + a, reverse)
            panel = sh.LineString(d["sliders"][0]["travel"]).buffer(0.04)
            if any(panel.intersects(sh.box(*f["box"])) for f in fixtures[a]):
                continue
            if any(panel.intersects(sh.Polygon(leaf["sweep"])) for q in own[a] for leaf in q["leaves"]):
                continue
            trial = {"rooms": [rs[a]], "doors": own[a] + [d], "furniture": fixtures[a]}
            if not clear(trial, 0.90):
                doors.append(d)
                used.add(a)
                break


def issue(case, rooms, params):
    for axis in (0, 1):
        points = sorted({q["box"][i] for q in rooms for i in (axis, axis + 2)})
        snapped = {}
        previous = None
        for value in points:
            if previous is None or value - previous > 0.000005:
                previous = value
            snapped[value] = previous
        for q in rooms:
            for i in (axis, axis + 2):
                q["box"][i] = snapped[q["box"][i]]
    rs = {r["id"]: r for r in rooms}
    walls = network(rooms)
    project = case["project"]
    doors = list(outside(project["layout_site"]["entrance_anchors"], rs, walls))
    hosts = {}
    furniture = []
    for r in rooms:
        x, y, u, v = r["box"]
        r.update(
            clear=[round(a, 6) for a in [x + 0.08, y + 0.08, u - 0.08, v - 0.08]],
            net=round((u - x - 0.16) * (v - y - 0.16), 6),
            seats=0,
        )
        if r["kind"] in {"lobby", "hall"}:
            furniture += commons(r)
    for w in walls:
        if len(w["spaces"]) < 2:
            continue
        a, b = w["spaces"]
        if rs[a].get("via") == b:
            hosts[a] = w
        if rs[b].get("via") == a:
            hosts[b] = w
        if {rs[s]["kind"] for s in (a, b)} == {"pharmacy", "pharmacy_counter"}:
            doors.append(opening(w, [a, b], "window", (w["length"] - 1.3) / 2, 1.3, "staff", "X-" + a))
        if not all(rs[k]["kind"] in TRANSIT for k in (a, b)) or w["length"] < 1.7:
            continue
        secured = (rs[a].get("zone") == "back") != (rs[b].get("zone") == "back")
        width = 1.22 if secured else min(5.4, w["length"] - 0.52)
        # Preserve a physical control point between public and staff paths.
        spaces = sorted((a, b), key=lambda k: rs[k].get("zone") != "back")
        mechanism = "automatic" if w["length"] >= 2.56 else "single"
        doors.append(
            opening(
                w,
                spaces,
                mechanism if secured else "open",
                (w["length"] - width) / 2,
                width,
                "staff" if secured else "all",
                "J-" + w["id"],
            )
        )
    for r in rooms:
        if r["kind"] in TRANSIT:
            continue
        if r["id"] not in hosts:
            raise ValueError("No active work face " + r["id"])
        host = hosts[r["id"]]
        ds = interior(r, host)
        doors.extend(ds)
        furniture += fit(r, host, ds[0])
    backdoors(walls, rs, furniture, doors)
    solid = solids(walls, doors)
    return {
        "version": VERSION,
        "params": params,
        "project": project,
        "revision": 1,
        "parent": None,
        "rooms": rooms,
        "walls": walls,
        "nodes": junctions(walls),
        "doors": doors,
        "solid": solid,
        "furniture": furniture,
        "inset": 0.08,
        "outset": 0.16,
    }
