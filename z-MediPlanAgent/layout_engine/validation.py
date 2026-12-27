"""Construction constraints and reachability, independent of trip scoring."""

import json
from hashlib import sha256
from math import isfinite

from shapely import LineString, Point, union_all
from .metric_precision import same_axis, box

from .accessibility import connectivity
from .boundaries import EXTERIOR, INTERIOR, column_audit
from .openings import BACK, common
from .public_space import primary, realized_programme
from .site import anchors, domain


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


def geometry(project, org, plan):
    errors = []
    rects = plan["boxes"]
    shapes = {k: box(*r) for k, r in rects.items()}
    area = union_all(list(shapes.values()))
    shell = area.buffer(EXTERIOR, join_style="mitre")
    if not domain(project).buffer(1e-6).covers(shell):
        errors.append("setback")
    if sum(p.area for p in shapes.values()) - area.area > 0.001:
        errors.append("overlap")
    if "sections" in org and area.geom_type == "Polygon":
        from .gardens import check

        errors.extend(check(org, plan, area))
    elif area.geom_type != "Polygon" or (len(area.interiors) and not plan.get("court")):
        errors.append("disconnected or enclosed gap")
    if plan.get("court"):
        from shapely import Polygon

        court = box(*plan["court"])
        if area.intersection(court).area or not domain(project).covers(court):
            errors.append("intrusion on reserved court")
        if area.geom_type == "Polygon" and any(
            not Polygon(r).covers(court) or Polygon(r).area > 2 * court.area for r in area.interiors
        ):
            errors.append("unassigned enclosed void")
    posts = union_all([box(x - 0.18, y - 0.18, x + 0.18, y + 0.18) for x, y in plan["columns"]])
    if not posts.is_empty and not domain(project).buffer(1e-6).covers(posts):
        errors.append("columns outside setback")
    clear = {
        k: round(s.buffer(-INTERIOR, join_style="mitre").difference(posts).area, 4) for k, s in shapes.items()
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
        if (
            not isfinite(d["width"])
            or d["width"] <= 0
            or a not in shapes
            or (d["kind"] != "entry" and b not in shapes)
        ):
            errors.append("invalid opening " + str(i))
            continue
        if d["kind"] == "entry":
            if (
                shapes[a].boundary.distance(Point(p)) > 0.001
                or area.boundary.distance(Point(p)) > 0.001
                or d["path"][0] != anchors(project)[d["anchor"]]
                or d["path"][-1] != p
                or LineString(d["path"]).relate_pattern(area, "T********")
            ):
                errors.append("exterior " + b)
            continue
        wall = common(rects[a], rects[b])
        if (
            not wall
            or d["axis"] != wall[0]
            or not same_axis(p[wall[0]], wall[1])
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
        elif "care" in org:
            continue  # Per-role interfaces are checked together below.
        elif project.get("campus"):
            desired = "staff" if room["zone"] in ("Z11", "Z12", "Z13") else "public"
            if not any(d["kind"] == desired for d in ports):
                errors.append("missing department access " + k)
        elif room["kind"] not in BACK:
            wanted = "window" if room["kind"] in {"pharmacy_counter", "registration"} else "public"
            if not any(d["kind"] == wanted for d in ports):
                errors.append("missing service interface " + k)
        elif any(d["kind"] != "staff" or plan["kinds"][h] != "staff" for d in ports):
            errors.append("unexpected public access " + k)
    if plan.get("exterior") == "wall_and_column_clearance":
        from .openings import exterior_errors

        errors.extend(exterior_errors(project, plan))
    for role in anchors(project) if project.get("campus") else ["main", "staff", "waste"]:
        if not any(d["b"] == "@" + role and d.get("anchor") == org[role] for d in plan["doors"]):
            errors.append("missing gate " + role)
    if "care" in org:
        from .clinical_access import verify

        errors.extend(verify(project, org["care"], plan))
    for pair in org["direct"]:
        if frozenset(pair) not in realized:
            errors.append("missing direct " + str(pair))
    for g in org["groups"]:
        for h in g["hubs"]:
            for k in h["rooms"]:
                if plan["access"].get(k) != primary(org, h["name"]) or plan["groups"].get(k) != g["name"]:
                    errors.append("wrong hub " + k)
    for k in project["rooms"]:
        if not any(k in (d["a"], d["b"]) and d["kind"] != "window" for d in plan["doors"]):
            errors.append("no usable door " + k)
    traffic = sum(s.area for k, s in shapes.items() if k not in project["rooms"])
    return dict(
        errors=errors,
        plan_id=geometry_id(plan),
        net=round(sum(clear.get(k, 0) for k in project["rooms"]), 3),
        clear=clear,
        footprint=round(shell.area, 3),
        axis_area=round(area.area, 3),
        traffic=round(traffic, 3),
        traffic_ratio=round(traffic / area.area, 5),
    )


def measure(project, org, plan):
    if plan.get("version")=="orthogonal/1" or org.get("version")=="traffic/1":
        from .building_review import measured
        return measured(project,org,plan)
    result = geometry(project, org, plan)
    if project.get("campus"):
        from .journeys import journeys

        if set(plan["access"]) != set(project["rooms"]) or any(
            plan["groups"].get(k) != r["service"] for k, r in project["rooms"].items()
        ):
            result["errors"].append("room or department drift")
        if not project["gross"][0] <= result["footprint"] <= project["gross"][1]:
            result["errors"].append(f"gross area {result['footprint']}")
        if result["clear"].get("$hall", 0) < project["brief"]["lobby"]:
            result["errors"].append("hall capacity")
        if column_audit(plan)["door_hits"]:
            result["errors"].append("column at opening")
        if plan.get("exterior") != "wall_and_column_clearance":
            result["errors"].append("missing outdoor verification")
        for key, entry in plan["entries"].items():
            gates = [d for d in plan["doors"] if d["kind"] == "entry" and d["b"] == "@" + key]
            if len(gates) != 1 or gates[0]["a"] != entry["space"] or gates[0]["anchor"] != entry["anchor"]:
                result["errors"].append("entry drift " + key)
        if set(plan["entries"]) != set(anchors(project)):
            result["errors"].append("missing entry metadata")
        if org.get("care", {}).get("version", 0) >= 5:
            from .transfer import inspect_access

            result.update(inspect_access(project, plan, result["errors"]))
            if "units" in org:
                from .cluster_review import review

                result["relations"] = review(project, org, plan, result["errors"])
            elif org["care"].get("requirements"):
                from .cluster_review import check_requirements

                result["relations"] = dict(relaxed=check_requirements(project,org,plan,result["errors"]))
            return result
        walks, errors = journeys(project, org, plan)
        result["errors"].extend(errors)
        result["lengths"] = {t["id"]: t["indoor"] for t in walks}
        result["reachable"] = len(walks)
        return result
    if plan.get("assembly"):
        from .structure import network
        import networkx as nx

        graph = network(plan)
        if not graph or not nx.is_connected(graph):
            result["errors"].append("disconnected circulation")
    if org.get("centres"):
        from .portals import actual, realized

        for centre in org["centres"]:
            key = actual(centre["id"])
            if result["clear"].get(key, 0) + 0.001 < centre["area"]:
                result["errors"].append("public area below intent " + key)

        result["errors"].extend(realized(project, org, plan))
        if org.get("programme"):
            result["errors"].extend(realized_programme(project, org, plan, result))
        if "allow" in org or org.get("work_doors"):
            from .relations import link_report

            links = link_report(org, plan)
            for label in ("missing", "forbidden", "unapproved"):
                for a, b in links[label]:
                    result["errors"].append(f"{label} link {a} {b}")
            if column_audit(plan)["door_hits"]:
                result["errors"].append("opening at column")
    failures = connectivity(project, org, plan)
    result["errors"].extend(failures)
    result["reachable"] = len(project["trips"]) - len(failures)
    return result
