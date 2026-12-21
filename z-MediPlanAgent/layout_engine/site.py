"""Locate independently packed groups against site approaches and a shared pedestrian street."""

from itertools import combinations, permutations
from math import dist
from collections import Counter
from itertools import pairwise
from shapely.geometry import Polygon, box
from .packing import Conflict, chains


def anchors(project):
    s = project["layout_site"]
    return {a["id"]: a["point"] for a in s["entrance_anchors"] + s.get("optional_anchors", [])}


def domain(project):
    site = project["layout_site"]
    if site["units"] != "m" or len(site["buildable_areas"]) != 1 or project.get("fixed_objects"):
        raise Conflict("requires one unobstructed metric parcel")
    p = site["buildable_areas"][0]["polygon"]
    region = Polygon(p["exterior"], p.get("holes", []))
    if not region.equals(box(*region.bounds)):
        raise Conflict("nonrectangular buildable region")
    return region


def validate(project, org):
    rooms = project["rooms"]
    groups = org["groups"]
    if not 1 <= len(groups) <= 8:
        raise Conflict("search budget supports 1 to 8 groups")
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
    x0, y0, x1, y1 = domain(project).bounds
    x, y = anchors(project)[org["main"]]
    face = min(range(4), key=lambda i: abs([y - y0, x - x1, y - y1, x - x0][i]))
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


def assign(project, org, parts, street, lane, weight, precheck=False):
    """Enumerate side assignments, then optimise longitudinal order and approach distance."""
    (width, height), world = site_frame(project, org)
    pts = anchors(project)
    groups = {p["group"]: p for p in parts}
    entries = {clinical_group(project, parts, k): v for k, v in org["entries"].items() if v != org["main"]}
    if len(set(entries.values())) < len(entries):
        raise Conflict("assign a distinct approach per split clinic")
    group_for = {k: p["group"] for p in parts for k in p["boxes"]}
    paths = Counter()
    for trip in project["trips"]:
        if trip["role"] in ("staff", "logistics", "waste"):
            continue
        for a, b in pairwise(trip["stops"]):
            g, h = group_for.get(a), group_for.get(b)
            if g != h:
                # A separate door serves the specified clinic and changes both ends of its journey.
                endpoint = next(
                    (
                        group_for[k]
                        for k in trip["stops"]
                        if group_for.get(k) in entries and project["rooms"][k]["kind"] == "consultation"
                    ),
                    None,
                )
                paths[g or endpoint, h or endpoint] += 1
    best = float("inf")
    result = None
    # Service galleries meet at the rear. The shorter wing may slide along the public axis.
    for n in range(1 if len(parts) > 1 else 0, len(parts) if len(parts) > 1 else 1):
        for left in combinations(groups, n):
            right = tuple(k for k in groups if k not in left)
            halves = [left, right]
            spans = [max((groups[g]["width"] + lane for g in side), default=0) for side in halves]
            if sum(spans) + street > width - 0.32 + 1e-6:
                continue
            depths = [sum(groups[g]["height"] + lane for g in side) + lane for side in halves]
            deep = max(depths)
            if deep > height - 0.32 + 1e-6:
                continue
            if precheck:
                return {}
            start = max(0.18, min((height - deep) * 0.26, height - deep - 0.16))
            centre = max(spans[0] + street / 2 + 0.16, min(width - spans[1] - street / 2 - 0.16, width / 2))

            def pos(x, y):
                return world(centre + x, start + y)

            trunk = deep - lane
            fixed = 0.8 * abs(depths[0] - depths[1]) + (weight + 4) * deep + dist(pts[org["main"]], pos(0, 0))
            if fixed >= best:
                continue
            # Avoid combinatorial permutation of rooms; only group order is enumerated here.
            for a in permutations(left):
                for b in permutations(right):
                    if org["first"] not in (*a[:1], *b[:1]):
                        continue
                    # Optimise the tradeoff between a staff return gallery and repeated patient detours.
                    gap = round(abs(depths[0] - depths[1]), 4)
                    shifts = [0]
                    if gap >= lane + 2 and left and right:
                        shifts += [gap]
                        if gap >= 2 * (lane + 2):
                            shifts.append(gap / 2)
                    for slide in shifts:
                        loc, points = {}, {}
                        cost = fixed + slide * 4.5
                        for i, stack in enumerate((a, b)):
                            sign = 2 * i - 1
                            y = deep - depths[i] + lane - (slide if depths[i] < deep else 0)
                            prev = None
                            for g in stack:
                                part = groups[g]
                                u = part["width"]
                                tip = part["boxes"][part["hubs"][-1]]
                                yc = y + (tip[1] + tip[3]) / 2
                                points[g] = (sign * (street + u) / 2, yc)
                                if g in entries:
                                    exterior = pos(sign * (street / 2 + u + lane), yc)
                                    cost += 3 * dist(pts[entries[g]], exterior)
                                if prev is not None:
                                    cost += abs(prev - u) * 1.2
                                loc[g] = [sign, round(y, 4)]
                                if g == org["first"]:
                                    cost += yc * 3.5
                                cost += (
                                    sum(
                                        1
                                        for k in part["owners"]
                                        if project["rooms"][k]["kind"]
                                        in ("registration", "pharmacy_counter", "triage")
                                    )
                                    * yc
                                    * 0.18
                                )
                                y += part["height"] + lane
                                prev = u
                        cost += sum(dist(points[x], points[y]) for x, y in org["near"])
                        points[None] = (0, 0)
                        cost += sum(
                            abs(points[g][1] - points[h][1]) * n * 0.68 for (g, h), n in paths.items()
                        )
                        if cost < best:
                            best = cost
                            result = dict(
                                loc=loc,
                                stacks=[list(a), list(b)],
                                centre=centre,
                                start=start,
                                trunk=round(trunk, 4),
                                street=street,
                                lane=lane,
                                entries=entries,
                            )
    if result is None:
        raise Conflict(
            "combined size exceeds buildable area; regroup or change approach",
            *[f"{p['group']} {p['width']}×{p['height']}" for p in parts],
        )
    return result
