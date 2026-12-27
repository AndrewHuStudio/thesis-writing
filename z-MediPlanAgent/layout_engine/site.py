"""Site and programme constraints."""

from itertools import pairwise
from shapely.geometry import LineString, Point, Polygon, box
from .packing import Conflict, chains


def anchors(project):
    s = project["layout_site"]
    return {a["id"]: a["point"] for a in s["entrance_anchors"] + s.get("optional_anchors", [])}


def anchor_roles(project):
    """ID is an identifier, not a role. Named historical gates keep compatibility."""
    legacy={"main":"patient","staff":"staff","logistics":"logistics","waste":"waste"}
    site=project["layout_site"]
    return {a["id"]:a.get("role",legacy.get(a["id"])) for a in site["entrance_anchors"]+site.get("optional_anchors",[])}


def primary_anchor(project):
    site=project["layout_site"]
    chosen=[a["id"] for a in site["entrance_anchors"] if a.get("primary")]
    if len(chosen)==1:return chosen[0]
    if not chosen and "main" in anchors(project):return "main"
    raise Conflict("one primary patient anchor required")


def redline(project):
    boundary = project["layout_site"]["boundary"]["polygon"]
    return Polygon(boundary["exterior"], boundary.get("holes", []))


def normal(project, key):
    ring = redline(project).exterior
    at = Point(anchors(project)[key])
    edge = min((LineString(s) for s in pairwise(ring.coords) if s[0] != s[1]), key=at.distance)
    (x, y), (u, v) = edge.coords
    scale = (1 if ring.is_ccw else -1) / edge.length
    return (v - y) * scale, (x - u) * scale


def approach_face(project, key):
    """Arrival side (west, south, east, north) from the local redline outward normal."""
    x, y = normal(project, key)
    return max(range(4), key=lambda i: (-x, -y, x, y)[i])


def domain(project):
    site = project["layout_site"]
    if site["units"] != "m" or len(site["buildable_areas"]) != 1 or project.get("fixed_objects"):
        raise Conflict("requires one unobstructed metric parcel")
    p = site["buildable_areas"][0]["polygon"]
    try:
        region = Polygon(p["exterior"], p.get("holes", []))
        parcel = redline(project)
    except (ValueError, KeyError, TypeError) as exc:
        raise Conflict("invalid metric rings") from exc
    if not all(r.is_valid and r.area > 0 for r in (region, parcel)) or not parcel.covers(region):
        raise Conflict("invalid redline or buildable region")
    return region


def validate(project, org):
    rooms = project["rooms"]
    groups = org["groups"]
    # In joint solving the group name is an ownership label. Only the legacy
    # assembly enumerates group order and needs a cap of eight.
    limit = 30 if org.get("programme") and org.get("centres") else 8
    if not 1 <= len(groups) <= limit:
        raise Conflict(f"search budget supports 1 to {limit} groups")
    names = [g["name"] for g in groups]
    ids, keys, hubs = [], [], []
    for g in groups:
        if not g["hubs"]:
            raise Conflict("missing hubs", g["name"])
        for h in g["hubs"]:
            key = h["name"]
            if not h["rooms"] or len(h["rooms"]) > 16:
                raise Conflict("assign 1 to 16 rooms per hub", key)
            keys.extend(h["rooms"])
            ids.extend(h["rooms"])
            hubs.append(key)
            if key in rooms:
                if rooms[key]["kind"] != "hall":
                    raise Conflict("only waiting may serve as hub", key)
                ids.append(key)
    duplicate = {k for k in ids if ids.count(k) > 1}
    mismatch = (set(ids) ^ rooms.keys()) | duplicate
    if mismatch:
        raise Conflict("missing, duplicated or unknown room IDs", *sorted(mismatch))
    if len(set(names)) != len(names) or len(set(hubs + keys)) != len(hubs + keys):
        raise Conflict("duplicate group or hub names")
    if any(x.startswith("$") for x in names + hubs + keys):
        raise Conflict("reserved name")
    if org["first"] not in names or any(k not in names for pair in org["near"] for k in pair):
        raise Conflict("first and near must use group.name, not hub.name or room IDs. Allowed", *names)
    for a, b in org["direct"]:
        if a not in keys or b not in keys or a == b:
            raise Conflict("direct needs distinct room IDs", a, b)
    for group in groups:
        for hub in group["hubs"]:
            chains(hub["rooms"], org["direct"])
    available = anchors(project)
    for k in [org["main"], org["staff"], org["waste"], *org["entries"].values()]:
        if k not in available:
            raise Conflict("unknown approach", k)
    for service in org["entries"]:
        if not any(r["service"] == service and r["kind"] == "consultation" for r in rooms.values()):
            raise Conflict("unknown clinical service", service)


def site_frame(project, org):
    allowed = domain(project)
    if not allowed.equals(box(*allowed.bounds)):
        raise Conflict("legacy assembly needs rectangular site; use joint solver")
    x0, y0, x1, y1 = allowed.bounds
    face = (approach_face(project, org["main"]) - 1) % 4
    w, h = x1 - x0, y1 - y0

    def world(u, v):
        return [(x0 + u, y0 + v), (x1 - v, y0 + u), (x1 - u, y1 - v), (x0 + v, y1 - u)][face]

    return ((w, h) if face % 2 == 0 else (h, w)), world


def clinical_group(project, parts, service):
    hits = [
        (
            sum(
                project["rooms"][k]["service"] == service and project["rooms"][k]["kind"] == "consultation"
                for k in p["owners"]
            ),
            p["group"],
        )
        for p in parts
    ]
    return max(hits)[1]
