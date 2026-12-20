"""Output site coordinates in metres. Never use the page or viewport transform as plan geometry."""

import json
from collections import Counter
from functools import lru_cache
from math import dist
from statistics import mean

import shapely as sh
from jsonschema import Draft202012Validator

from core.workspace import ROOT
from tools.layout17.frame import world
from tools.layout17.measure import facts
from tools.layout17.topology import zone
from tools.layout_geometry.audit import fingerprint

from .findings import findings

PRIMARY = ("patient", "staff", "logistics", "waste", "emergency", "inpatient")
SCHEMA = "mediplan.review/1"


@lru_cache(maxsize=1)
def validator():
    schema = json.loads((ROOT / "contracts/schemas/review.json").read_text(encoding="utf8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate(document):
    # Disallow non-JSON floats even when a permissive JSON encoder is used by the caller.
    json.dumps(document, allow_nan=False)
    validator().validate(document)
    scenes = [document] if "sceneId" in document else [document["before"], document["after"]]
    for view in scenes:
        if fingerprint({k: v for k, v in view.items() if k != "sceneId"}) != view["sceneId"]:
            raise ValueError("Scene changed after review")
    if len(scenes) == 2 and document["comparison"] != differences(*scenes):
        raise ValueError("Stale comparison")
    return document


def index(rows):
    data = {r["id"]: r for r in rows}
    if len(data) != len(rows):
        raise ValueError("Duplicate object id")
    return data


def routes_for(journeys, entries, rooms, doors):
    routes = []
    counts = {k: Counter() for k in rooms}
    for role, trips in journeys["routes"].items():
        for i, t in enumerate(trips):
            if t["target"] not in rooms or set(t["rooms"]) - rooms.keys():
                raise ValueError("Unknown route space")
            if any(k not in doors or doors[k]["kind"] == "window" for k in t["doors"]):
                raise ValueError("Invalid passage or service window")
            points = t["points"]
            ends = [t["stops"][0], t["stops"][-1]]
            if set(t["stops"]) - entries.keys() - rooms.keys():
                raise ValueError("Unknown stop")
            if abs(sh.LineString(points).length - t["length_m"]) > 0.0001:
                raise ValueError("Incorrect indoor length")
            full = list(points)
            door_ids = list(t["doors"])
            for end in (0, -1):
                if ends[end] not in entries:
                    continue
                e = entries[ends[end]]
                path = e["approach"]
                if dist(points[end], path[-1]) > 1e-5:
                    raise ValueError("Disconnected approach")
                if end == 0:
                    full = path[:-1] + full
                    door_ids.insert(0, e["door"])
                else:
                    full += path[-2::-1]
                    door_ids.append(e["door"])
            if not entries.keys() & set(ends):
                raise ValueError("Missing arrival")
            for key in set(t["rooms"]):
                counts[key][role] += 1
            routes.append(dict(
                id=f"{role}/{i+1}", role=role, target=t["target"], stops=t["stops"],
                entryIds=[k for k in ends if k in entries], roomIds=t["rooms"], doorIds=door_ids,
                points=points, indoorM=t["length_m"], fullPoints=full,
                totalM=round(sh.LineString(full).length, 4),
            ))
    return routes, counts


def scene(approved, case, plan, organization, metrics, *, candidate, sources):
    """Read the results of the independent reassessment, never the candidate's self-score."""
    # Import the research evaluators only after the formal application registry is ready.
    from tools.layout18.geometry import exposure
    from tools.layout18.judgment import measure

    review = metrics.get("hospital")
    if not review or not review["ok"] or review["issues"] or review["journeys"]["issues"]:
        raise ValueError("No verified circulation")
    site = plan["project"]["layout_site"]
    if plan["project"] != case["project"] or case.get("basis") != approved.get("basis"):
        raise ValueError("Project or basis changed")
    if site["units"] != "m" or site["frame"] != ("local metric" if case.get("basis") else "XY east / north"):
        raise ValueError("Unknown metric basis")
    rooms = index(plan["rooms"])
    doors = index(plan["doors"])
    entries = metrics["entries"]
    anchors = index(site["entrance_anchors"])
    if entries.keys() != anchors.keys():
        raise ValueError("Incomplete entries")
    for k, e in entries.items():
        d = doors[e["door"]]
        if (d["kind"] == "window" or d["spaces"] != [e["first"], k]
                or dist(e["approach"][0], anchors[k]["point"]) > 1e-5
                or sh.LineString(d["segment"]).distance(sh.Point(e["approach"][-1])) > 1e-5):
            raise ValueError("Invalid exterior door")

    def xy(points):
        # Preserve full precision for measurements, round only emitted coordinates to micrometres.
        geom = world(sh.MultiPoint(list(points)), case)
        return [[round(p.x, 6), round(p.y, 6)] for p in geom.geoms]

    def polygon(data):
        return dict(exterior=xy(sh.LinearRing(data["exterior"]).coords),
                    holes=[xy(sh.LinearRing(h).coords) for h in data.get("holes", [])])

    land = polygon(site["boundary"]["polygon"])
    trips, counts = routes_for(review["journeys"], entries, rooms, doors)
    measured = dict(plan=plan, case=case, organization=organization, review=review, clearance={"entries": entries})
    measured["facts"] = facts(measured)
    objectives = measure(measured)
    glazing = exposure(plan)["by_use"]["consultation"]
    issues = findings(entries, trips, rooms, glazing, review["metrics"]["straight"], xy)
    number = Counter(i["code"] for i in issues)
    if (number["staff_wait"] != objectives["staff_wait"] or number["waste_public"] != objectives["waste_public"]
            or number["clean_soiled_contact"] != objectives["clean_pairs"]
            or number["window_missing"] + number["window_obstructed"] != objectives["blind"]):
        raise ValueError("Unlocated circulation or exposure warning")
    for t in trips:
        t["points"] = xy(t["points"])
        t["fullPoints"] = xy(t["fullPoints"])
    spaces = []
    for k, r in rooms.items():
        spaces.append(dict(
            id=k, name=r["name"], group=r["group"], kind=r["kind"],
            zone=r.get("function_zone") or zone(r), points=xy(sh.box(*r["box"]).exterior.coords),
            heat=sum(counts[k][role] for role in PRIMARY), byRole=dict(counts[k]),
        ))
    summary = {}
    for role in review["journeys"]["routes"]:
        lengths = [t["totalM"] for t in trips if t["role"] == role]
        if lengths:
            summary[role] = dict(count=len(lengths), meanM=round(mean(lengths), 2), maxM=max(lengths))
    if abs(summary["patient"]["meanM"] - objectives["total"]) > 0.011:
        raise ValueError("Route and study metrics disagree")
    data = dict(
        schema=SCHEMA, candidate=candidate, sources=sources, planId=fingerprint(plan),
        briefId=fingerprint(approved), frame=dict(units="m", space="siteXY", level=1,
            basis=case.get("basis"), boundary=land, buildable=[polygon(a["polygon"]) for a in site["buildable_areas"]]),
        rooms=spaces, routes=trips, issues=issues,
        openings=[dict(id=d["id"], kind=d["kind"], spaces=d["spaces"], points=xy(d["segment"]))
                  for d in doors.values()],
        entries=[dict(id=k, role=e["role"], doorId=e["door"], proposed=bool(anchors[k].get("proposed")),
                      points=xy(e["approach"])) for k, e in entries.items()],
        windows=[dict(roomId=w["room"], points=xy(w["segment"])) for w in plan["windows"]],
        metrics=objectives, flows=summary, footprintM2=measured["facts"]["area_m2"],
        warnings=review["warnings"], unverified=["实际人流与拥堵", "医疗工艺与感染控制", "消防与无障碍", "采光与通风"],
    )
    return validate(data | {"sceneId": fingerprint(data)})


def differences(before, after):
    from tools.layout18.judgment import compare

    if before["briefId"] != after["briefId"] or before["frame"] != after["frame"]:
        raise ValueError("Cannot overlay different briefs or site frames")
    a, b = index(before["rooms"]), index(after["rooms"])
    changes = {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys())}
    changes["changed"] = sorted(
        k for k in a.keys() & b.keys()
        if any(a[k][f] != b[k][f] for f in ("points", "kind", "zone", "group", "name"))
    )
    return compare(before["metrics"], after["metrics"]) | {"rooms": changes}


def compare_scenes(before, after):
    """Keep both complete geometries so host switching needs no remeshing or coordinate guessing."""
    return validate(dict(schema=SCHEMA, before=before, after=after, comparison=differences(before, after)))
