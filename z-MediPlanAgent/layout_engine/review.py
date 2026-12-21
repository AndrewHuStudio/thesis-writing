"""Independent read-back of room schedule, actual portals, protected objects and journeys."""

from collections import defaultdict
from statistics import mean
from hashlib import sha256
import json
from shapely import box, union_all, LineString, Point
from .routes import walks
from .site import domain, anchors
from .openings import common, BACK


def exterior_waste(plan):
    """Report conflicting routes separately from a shared drop-off point."""
    gates = {d["b"]: LineString(d["path"]) for d in plan["doors"] if d["kind"] == "entry"}
    issues = []
    for key, waste in gates.items():
        if not key.startswith("@waste"):
            continue
        for role, approach in gates.items():
            if role.startswith("@waste") or waste.disjoint(approach):
                continue
            shared = waste.intersection(approach)
            same = waste.coords[0] == approach.coords[0]
            if same and shared.equals(Point(waste.coords[0])):
                kind = "shared_anchor"
            else:
                kind = "overlap" if shared.length > 1e-6 else "crossing"
            issues.append(
                {
                    "door": key,
                    "with": role,
                    "type": kind,
                    "point": [round(n, 4) for n in shared.representative_point().coords[0]],
                }
            )
    return issues


def fingerprint(value):
    return sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()


def geometry_id(plan):
    return fingerprint({k: plan[k] for k in ("boxes", "doors", "grid", "columns")})


def protected(plan, group):
    fixed = {k for k in plan["boxes"] if plan["groups"].get(k) != group}
    doors = [d for d in plan["doors"] if d["a"] in fixed and (d["b"] in fixed or d["b"].startswith("@"))]
    return fingerprint(
        dict(
            boxes={k: plan["boxes"][k] for k in fixed},
            doors=doors,
            columns=plan["columns"],
            grid=plan["grid"],
        )
    )


def measure(project, org, plan):
    errors = []
    rects = plan["boxes"]
    shapes = {k: box(*r) for k, r in rects.items()}
    area = union_all(list(shapes.values()))
    shell = area.buffer(0.16, join_style="mitre")
    if not domain(project).buffer(1e-6).covers(shell):
        errors.append("setback")
    if sum(p.area for p in shapes.values()) - area.area > 0.001:
        errors.append("overlap")
    if area.geom_type != "Polygon" or len(area.interiors):
        errors.append("disconnected or enclosed gap")
    posts = union_all([box(x - 0.18, y - 0.18, x + 0.18, y + 0.18) for x, y in plan["columns"]])
    clear = {
        k: round(s.buffer(-0.1, join_style="mitre").difference(posts).area, 4) for k, s in shapes.items()
    }
    if clear.get("$hall", 0) < project.get("minimum_lobby", 0):
        errors.append("lobby")
    for k, r in project["rooms"].items():
        if k not in shapes:
            errors.append("missing " + k)
            continue
        x, y, u, v = rects[k]
        if (
            clear[k] < max(r["area"], r.get("minimum", 0)) - 0.001
            or clear[k] > r["cap"] + 0.001
            or min(u - x, v - y) - 0.2 < r["short"] - 0.001
        ):
            errors.append(f"area/dimension {k} {clear[k]}")
    realized = set()
    for i, d in enumerate(plan["doors"]):
        a, b = d["a"], d["b"]
        p = d["point"]
        if d["kind"] == "entry":
            if (
                area.boundary.distance(Point(p)) > 0.001
                or d["path"][0] != anchors(project)[d["anchor"]]
                or d["path"][-1] != p
                or LineString(d["path"]).relate_pattern(area, "T********")
            ):
                errors.append("exterior " + b)
            continue
        wall = common(rects[a], rects[b])
        if (
            not wall
            or p[wall[0]] != wall[1]
            or not wall[2] + d["width"] / 2 <= p[1 - wall[0]] <= wall[3] - d["width"] / 2
        ):
            errors.append("invalid opening " + str(i))
        if d["kind"] == "direct":
            realized.add(frozenset((a, b)))
    for k, h in plan["access"].items():
        room = project["rooms"][k]
        ports = [d for d in plan["doors"] if d["a"] == k and d["b"] == h]
        if plan.get("assembly"):
            types = {d["kind"] for d in ports}
            need = (
                {"staff", "window"}
                if room["kind"] in ("registration", "pharmacy_counter")
                else ({"staff"} if room["kind"] in BACK else {"public"})
            )
            if not need <= types:
                errors.append("no assigned interface " + k)
            if k in org["secondary"] and not any(
                d["a"] == k and d["b"] != h and d["kind"] == "staff" for d in plan["doors"]
            ):
                errors.append("missing secondary " + k)
        elif room["kind"] not in BACK:
            wanted = "window" if room["kind"] in {"pharmacy_counter", "registration"} else "public"
            if not any(d["kind"] == wanted for d in ports):
                errors.append("missing service interface " + k)
        elif any(d["kind"] != "staff" or plan["kinds"][h] != "staff" for d in ports):
            errors.append("unexpected public access " + k)
    if plan.get("exterior") == "wall_and_column_clearance":
        from .openings import exterior_errors

        errors.extend(exterior_errors(project, plan))
    for role in ["main", "staff", "waste"]:
        if not any(d["b"] == "@" + role and d.get("anchor") == org[role] for d in plan["doors"]):
            errors.append("missing gate " + role)
    for pair in org["direct"]:
        if frozenset(pair) not in realized:
            errors.append("missing direct " + str(pair))
    for g in org["groups"]:
        for h in g["hubs"]:
            for k in h["rooms"]:
                if plan["access"].get(k) != h["name"] or plan["groups"].get(k) != g["name"]:
                    errors.append("wrong hub " + k)
    routes, fails = walks(project, org, plan)
    errors.extend(fails)
    tasks = defaultdict(list)

    for t in routes:
        tasks[t["role"]].append(t["indoor"])
        if t["role"] in ("patient", "main_counter"):
            for k in t["stops"]:
                room = project["rooms"].get(k)
                if room and room["kind"] == "consultation":
                    expected = org["entries"].get(room["service"], org["main"])
                    if t["entry"] != expected:
                        errors.append("wrong approach " + t["id"])

    for k in project["rooms"]:
        if not any(k in (d["a"], d["b"]) and d["kind"] != "window" for d in plan["doors"]):
            errors.append("no usable door " + k)
    indoor = {role: dict(count=len(v), mean=round(mean(v), 2), maximum=max(v)) for role, v in tasks.items()}

    def crossed(role, targets):
        return [t["id"] for t in routes if t["role"] == role and set(t["cells"]) & targets]

    waiting = {k for k, v in project["rooms"].items() if v["kind"] == "hall"}
    public = {k for k, v in plan["kinds"].items() if v in ("public", "cross")}
    clean = {k for t in routes if t["role"] == "logistics" for k in t["cells"] if not k.startswith("@")}
    issues = dict(
        staff_wait=crossed("staff", waiting),
        waste_public=crossed("waste", public),
        waste_clean=crossed("waste", clean),
    )
    if plan.get("exterior") == "wall_and_column_clearance":
        issues["exterior_waste"] = exterior_waste(plan)
    issues["direct_risk"] = []
    for a, b in org["direct"]:
        uses = {project["rooms"][k]["kind"] for k in (a, b)}
        if uses == {"consultation"} or "waste_handling" in uses:
            issues["direct_risk"].append([a, b])
    issues["dispensing_link"] = []
    for k, r in project["rooms"].items():
        if r["kind"] == "pharmacy_counter" and not any(
            k in edge and any(project["rooms"][j]["kind"] == "pharmacy" for j in edge)
            for edge in org["direct"]
        ):
            issues["dispensing_link"].append(k)
    traffic = sum(s.area for k, s in shapes.items() if k not in project["rooms"])
    return dict(
        errors=errors,
        issues=issues,
        routes=routes,
        indoor=indoor,
        plan_id=geometry_id(plan),
        net=round(sum(clear.get(k, 0) for k in project["rooms"]), 3),
        clear=clear,
        footprint=round(shell.area, 3),
        axis_area=round(area.area, 3),
        traffic=round(traffic, 3),
        traffic_ratio=round(traffic / area.area, 5),
    )
