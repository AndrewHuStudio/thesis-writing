"""Secondary sensitivity analysis. Do not use this in the frozen solution ranking."""

from collections import Counter, defaultdict
from statistics import median

from shapely import LineString, Point, box, get_parts, union_all

from . import DOC, OUT
from .bench import get, write
from .issue import csv, designs


def passage(room, door, r):
    (a, b), (c, d) = door["segment"]
    x, y, u, v = room["clear"]
    if a == c:
        target = (x + r if a < x else u - r, (b + d) / 2)
    else:
        target = ((a + c) / 2, y + r if b < y else v - r)
    return LineString([((a + c) / 2, (b + d) / 2), target])


def clear(plan, width):
    """Axis-aligned square routed through each midpoint, with the leaves held at 90 degrees."""
    half = width / 2
    # A buffer on a rectangular obstacle with mitred corners is exact for a translating square.
    obstacles = defaultdict(list)
    for f in plan["furniture"]:
        obstacles[f["room_id"]].append(box(*f["box"]).buffer(half, join_style="mitre"))
    doors = defaultdict(list)
    for door in plan["doors"]:
        a, b = door["spaces"]
        if door["kind"] == "window":
            if door["role"] == "patient":
                doors[b].append(door)
            continue
        doors[a].append(door)
        doors[b].append(door)
        panels = [[s["hinge"], s["tip"]] for s in door["leaves"]] + [s["panel"] for s in door["sliders"]]
        for panel in panels:
            obstacles[a].append(LineString(panel).buffer(half + 0.025, cap_style="square"))
    issues = []
    for room in plan["rooms"]:
        key = room["id"]
        blockers = union_all(obstacles[key])
        domain = box(*room["clear"]).buffer(-half, join_style="mitre") - blockers
        stop = room.get("approach", room["clear"])
        target = box(*stop).centroid
        parts = [g for g in get_parts(domain) if g.covers(target)]
        if not parts:
            issues.append([key, "stop", room["kind"]])
        for d in doors[key]:
            leg = passage(room, d, half + 0.001)
            if d["kind"] != "window" and d["clear_width"] < width:
                problem = "width"
            elif d["kind"] != "window" and leg.intersects(blockers):
                problem = "throat"
            elif not domain.covers(Point(leg.coords[-1])):
                problem = "landing"
            elif parts and not any(g.covers(Point(leg.coords[-1])) for g in parts):
                problem = "split"
            else:
                continue
            issues.append([key, problem, room["kind"], d["id"]])
    return issues


def room_data(plan, trips):
    main = defaultdict(set)
    for d in plan["doors"]:
        if d["kind"] != "window":
            a, b = d["spaces"]
            main[a].add(b)
            main[b].add(a)
    branch = group = 0
    kinds = {r["id"]: r for r in plan["rooms"]}
    for t in trips["patient"]:
        _, hall, clinic, _ = t["stops"]
        branch += int(hall in main[clinic] or bool(main[hall] & main[clinic]))
        group += int(kinds[hall]["group"] == kinds[clinic]["group"])
    dimensions = []
    for r in kinds.values():
        if r["kind"] == "consultation":
            a, b, x, y = r["clear"]
            dimensions.append(sorted([x - a, y - b]))
    edges = [d["clear_width"] for d in plan["doors"] if d["kind"] != "window"]
    return {
        "all_spaces": len(kinds),
        "clinics": len(dimensions),
        "same_branch": branch,
        "same_group": group,
        "short_min": min(v[0] for v in dimensions),
        "short_median": median(v[0] for v in dimensions),
        "long_median": median(v[1] for v in dimensions),
        "max_aspect": max(v[1] / v[0] for v in dimensions),
        "min_opening": min(edges),
        "wall_count": len(plan["walls"]),
        "furniture": len(plan["furniture"]),
        "clean": sum(r["kind"] == "sterile_supply" for r in kinds.values()),
        "soiled": sum(r["kind"] == "waste_handling" for r in kinds.values()),
    }


def run():
    rows = []
    failures = {}
    for code, file in designs():
        plan = get(file)
        trips = get(OUT / "drawings" / (code + ".paths.json"))
        row = {"sheet": code, **room_data(plan, trips)}
        for width in (0.6, 0.9, 1.1):
            issues = clear(plan, width)
            label = str(round(width * 100))
            failures[code + "/" + label] = issues
            counts = Counter(e[1] for e in issues)
            row.update({k + label: counts[k] for k in ("width", "throat", "landing", "split", "stop")})
            row["affected" + label] = len({e[0] for e in issues})
        rows.append(row)
    write(OUT / "clearance.json", failures)
    csv(DOC / "clearance.csv", rows)
    for label in ("60", "90", "110"):
        print(label, sum(r["affected" + label] for r in rows))


if __name__ == "__main__":
    run()
