"""Door assignment, control points, safe column offsets, facade glazing and equipment."""

from math import dist

import shapely as sh

from experiments.layout10.clearance import clear
from tools.layout10.doors import opening
from tools.layout10.walls import network, solids
from tools.layout12.detail import issue
from tools.layout14.generate import lattice
from tools.layout14.resolve import resolve
from tools.layout15.generate import enrich


def choose_gates(rows, anchors):
    rooms = {r["id"]: r for r in rows}
    mass = sh.union_all([sh.box(*r["box"]) for r in rows])
    if mass.geom_type != "Polygon":
        raise ValueError("Unconnected wings")
    faces = []
    for wall in network(rows):
        if len(wall["spaces"]) != 1 or wall["length"] < 2.12:
            continue
        k = wall["spaces"][0]
        if rooms[k]["kind"] != "corridor":
            continue
        edge = sh.LineString(wall["axis"])
        if mass.exterior.covers(edge):
            faces.append((k, edge.centroid.coords[0], wall["normal"], wall["length"]))
    used = {a["first"] for a in anchors if a.get("first")}

    def priority(t):
        return (t["role"] != "waste", t.get("proposed", False), t["role"] == "logistics", t["id"])

    for a in sorted(anchors, key=priority):
        if a.get("primary") or a.get("first"):
            used.add(a.get("first", "windlock"))
            continue
        role = a["role"]
        allowed = {"emergency": "urgent:door", "ambulance": "urgent:door", "inpatient": "transfer:door"}
        if role in allowed:
            a["first"] = allowed[role]
            used.add(a["first"])
            continue
        rear = role in {"logistics", "staff", "waste"}
        candidates = [
            f
            for f in faces
            if f[0] != "work"
            and f[0] not in used
            and (rooms[f[0]].get("zone") == "back") == rear
            and not f[0].startswith(("transfer:", "urgent:"))
        ]
        if not candidates:
            raise ValueError("No separate facade for " + role)

        def cost(face, a=a, role=role):
            k, p, n, length = face
            preferred = {"logistics": ["ops:back", "drugrail", "lab:relay"], "staff": []}
            override = role in ("staff", "waste") and k.endswith(":rail") or k in preferred.get(role, [])
            adjacent = 0
            if a.get("groups"):
                adjacent = min(
                    (sh.box(*r["box"]).distance(sh.Point(p)) for r in rows if r["group"] in a["groups"]),
                    default=0,
                )
            return (
                dist(p, a["point"])
                + 1.2 * max(0, sum((u - v) * i for u, v, i in zip(a["point"], p, n)))
                + adjacent
                - (145 if role in ("staff", "waste") else 65) * override
                + 18 * (length < 2.65)
            )

        a["first"] = min(candidates, key=cost)[0]
        used.add(a["first"])


def facade(plan):
    # Split the exterior into buildable intervals between columns and door clearances.
    posts = [sh.box(*p["box"]).buffer(0.36) for p in plan["grid"]["columns"]]
    protected = sh.union_all(posts + [sh.LineString(d["segment"]).buffer(0.66) for d in plan["doors"]])
    rooms = {r["id"]: r for r in plan["rooms"]}
    result = []
    for wall in plan["walls"]:
        if len(wall["spaces"]) != 1:
            continue
        key = wall["spaces"][0]
        if rooms[key]["kind"] not in {
            "office",
            "staff_support",
            "consultation",
            "observation",
            "corridor",
            "lobby",
            "treatment",
            "service",
            "laboratory",
            "examination",
            "hall",
        }:
            continue
        for line in sh.get_parts(sh.LineString(wall["axis"]) - protected):
            if line.length < 2.25:
                continue
            count = max(1, round(line.length / 4.2))
            for j in range(count):
                mid = line.length * (j + 0.5) / count
                half = min(1.65, line.length / count / 2 - 0.47)
                segment = [list(line.interpolate(s).coords[0]) for s in (mid - half, mid + half)]
                result.append(
                    {"wall": wall["id"], "room": key, "segment": segment, "width": round(2 * half, 4)}
                )
    return result


def fittings(p):
    ids = {r["id"]: r for r in p["rooms"]}
    for obj in list(p["furniture"]):
        r = ids[obj["room_id"]]
        use = r.get("use")
        if (
            use in {"ct", "mr", "dr", "draw", "ecg", "biochem", "hematology", "urgent_lab", "sonography"}
            and obj["kind"] == "equipment"
        ):
            obj["device"] = use
        if use in {"rescue", "observe", "bed_stage"} and obj["kind"] == "bed":
            x, y, u, v = obj["box"]
            a, b, c, d = r["clear"]
            for i in range(1, 4):
                candidate = [x - i * 2, y, u - i * 2, v] if v - y > u - x else [x, y - i * 2, u, v - i * 2]
                if not sh.box(a, b, c, d).covers(sh.box(*candidate).buffer(0.15)):
                    continue
                free = sh.box(*candidate).buffer(0.42)
                if any(free.intersects(sh.box(*f["box"])) for f in p["furniture"]):
                    continue
                if any(
                    free.intersects(sh.Polygon(l["sweep"]))
                    for door in p["doors"]
                    for l in door["leaves"]
                    if r["id"] in door["spaces"]
                ):
                    continue
                if any(free.intersects(sh.box(*col["box"])) for col in p["grid"]["columns"]):
                    continue
                p["furniture"].append({"kind": "bed", "box": candidate, "room_id": r["id"], "extra": True})
    for r in p["rooms"]:
        if r.get("use") in ("slow", "parent", "play", "family"):
            for f in p["furniture"]:
                if f["room_id"] == r["id"] and f["kind"] == "cabinet":
                    f["kind"] = "bench"


def arrange(c, rows, points, params):
    choose_gates(rows, c["project"]["layout_site"]["entrance_anchors"])
    p = issue(c, rows, params)
    p.update(
        grid=lattice(points, {"mode": "joint", "pitch": params["pitch"]}),
        version="Layout16",
        centres=c["centres"],
    )
    enrich(p)
    # Additional beds are only fitted from the originally issued bed.
    fittings(p)
    resolve(p)
    refit_chairs(p)
    posts = sh.union_all([sh.box(*s["box"]) for s in p["grid"]["columns"]])
    rooms = {r["id"]: r for r in rows}
    walls = {w["id"]: w for w in p["walls"]}
    doors = []
    for d in p["doors"]:
        a, b = d["spaces"]
        wall = walls[d["wall_id"]]
        if d["id"].startswith("B-") and (
            posts.intersects(sh.LineString(d["segment"]).buffer(0.22))
            or any(posts.intersects(sh.LineString(s["travel"]).buffer(0.07)) for s in d["sliders"])
        ):
            continue
        if d["id"].startswith("J-"):
            if {a, b} == {"west:walk", "urgent:route"} and "diagnostic" in rooms:
                # Reserve the spur for transfers. The outpatient connection is at diagnostic.
                continue
            if rooms[a].get("zone") == "back" and a.endswith(":side") and rooms[b].get("zone") != "back":
                x, y, u, v = rooms[a]["box"]
                i, j = d["segment"]
                if (u - x < v - y) == (i[0] == j[0]):
                    continue
            if {a, b} in ({"porch0", "lobby"}, {"porch1", "pickup"}):
                offset = 0.42 if (params["turn"] in (0, 3)) == ("porch0" in (a, b)) else wall["length"] - 2.82
                d = opening(wall, [a, b], "open", offset, 2.4, "all", d["id"])
            elif {a, b} == {"north:node", "north:link"}:
                # Keep a quiet side for the desk and seating; open the side near vertical transfer.
                width = 2.52
                offset = 0.46 if params["turn"] in (0, 3) else wall["length"] - 0.46 - width
                d = opening(wall, [a, b], "open", offset, width, "all", d["id"])
            elif {a, b} == {"lobby", "pickup"}:
                off = 0.36 if params["turn"] in (1, 2) else wall["length"] - 3.36
                d = opening(wall, [a, b], "open", off, 3, "all", d["id"])
            elif d["kind"] == "open":
                lo = max(0.37, d["offset"])
                hi = min(wall["length"] - 0.37, d["offset"] + d["width"])
                if hi - lo >= 1.25:
                    d = opening(wall, [a, b], "open", lo, hi - lo, "all", d["id"])
        doors.append(d)
    for w in walls.values():
        if "lab:back" not in w["spaces"] or len(w["spaces"]) != 2:
            continue
        key = next(k for k in w["spaces"] if k != "lab:back")
        if rooms[key].get("use") == "specimen":
            doors.append(
                opening(w, [key, "lab:back"], "window", w["length"] / 2 - 0.6, 1.2, "staff", "X-specimen")
            )
    p["doors"] = doors
    blocked = {part for issue in clear(p, 0.9) for part in issue if part.startswith("B-")}
    p["doors"] = [d for d in doors if d["id"] not in blocked]
    p["solid"] = solids(p["walls"], p["doors"])
    benches(p)
    p["windows"] = facade(p)
    return p


def benches(p):
    protected = sh.union_all(
        [sh.box(*c["box"]).buffer(0.3) for c in p["grid"]["columns"]]
        + [sh.LineString(d["segment"]).buffer(1.52) for d in p["doors"]]
        + [sh.box(*f["box"]).buffer(0.5) for f in p["furniture"]]
    )
    sh.prepare(protected)
    for r in p["rooms"]:
        if r["id"] not in ("diagnostic", "sample:wait", "urgent:door", "transfer:door", "north:link"):
            continue
        a, b, c, d = r["clear"]
        long = c - a > d - b
        for j in range(int(((c - a) if long else (d - b)) / 2.1)):
            offset = 0.4 + 2.1 * j
            opts = (
                [[a + offset, y, a + offset + 1.62, y + 0.54] for y in (b + 0.14, d - 0.68)]
                if long
                else [[x, b + offset, x + 0.54, b + offset + 1.62] for x in (a + 0.14, c - 0.68)]
            )
            for coords in opts:
                if protected.intersects(sh.box(*coords)):
                    continue
                p["furniture"].append({"kind": "bench", "room_id": r["id"], "box": coords})
                break


def refit_chairs(plan):
    by_id = {r["id"]: r for r in plan["rooms"]}
    cols = [sh.box(*c["box"]) for c in plan["grid"]["columns"]]
    for f in plan["furniture"]:
        if f["kind"] != "chair":
            continue
        k = f["room_id"]
        obstacles = [sh.box(*r["box"]) for r in plan["furniture"] if r is not f and r["room_id"] == k]
        if not any(sh.box(*f["box"]).intersection(b).area > 1e-6 for b in obstacles):
            continue
        r = by_id[k]
        obstacles += cols + [
            sh.Polygon(l["sweep"]) for d in plan["doors"] if k in d["spaces"] for l in d["leaves"]
        ]
        if r.get("approach"):
            obstacles.append(sh.box(*r["approach"]))
        x, y, u, v = f["box"]
        candidates = []
        for i in range(-10, 11):
            for j in range(-10, 11):
                target = [x + 0.12 * i, y + 0.12 * j, u + 0.12 * i, v + 0.12 * j]
                g = sh.box(*target).buffer(0.025)
                if sh.box(*r["clear"]).covers(g) and not any(g.intersects(q) for q in obstacles):
                    candidates.append((i * i + j * j, target))
        if candidates:
            f["box"] = min(candidates)[1]
