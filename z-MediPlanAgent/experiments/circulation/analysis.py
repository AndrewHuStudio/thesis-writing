"""Compare completed designs. This module cannot publish a plan."""

from collections import defaultdict
from statistics import mean
from shapely import LineString, Point
from layout_engine.validation import geometry
from .routes import walks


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


def measure(project, org, plan):
    result = geometry(project, org, plan)
    errors = result["errors"]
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
    return result | dict(issues=issues, routes=routes, indoor=indoor)
