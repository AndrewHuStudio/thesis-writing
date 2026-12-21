"""Joint design search. Only issued walls, portals and rerouted paths can enter results."""

from copy import deepcopy

import networkx as nx
import shapely as sh

from experiments.layout10.clearance import clear
from tools.layout10.doors import opening
from tools.layout10.walls import network, solids
from tools.layout12.review import audit
from tools.layout14.schedule import brief_issues
from tools.layout14.check import inspect
from tools.layout14.city import move
from tools.layout14.framework import certify
from tools.layout14.paths import clearance_paths
from tools.layout16.detail import arrange
from tools.layout16.review import examine
from tools.layout_geometry.audit import fingerprint

from .parts import units
from .tiles import Pose
from .topology import intent, scheme, zone


def compile_plan(c, g, item, reverse=()):
    center, parts = units(c, g, item["pitch"], reverse)
    pods = {"entry": center, **parts}
    rows = []
    pillars = []
    poses = [Pose(**p) for p in item["poses"]]
    # At a common frontage retain the receiving bank's jamb-aligned frame.
    # Omit the overlapping free-edge supports of its host before placing columns.
    shared = {}
    for p in poses:
        if p.reach < 0 and p.host != "entry":
            shared.setdefault(p.host, []).append(sh.LineString([p.pt(0, 0), p.pt(pods[p.key].length, 0)]))
    for p in poses:
        unit = pods[p.key]
        block, pins = p.materialize(unit, "walk:" + p.host)
        for r in block:
            r["part"] = p.key
        rows.extend(block)
        for xy in pins:
            if any(edge.distance(sh.Point(xy)) < 0.00001 for edge in shared.get(p.key, ())):
                continue
            pillars.append(xy)
    kept = []
    for x, y in pillars:
        if not any(abs(x - a) < 1.64 and abs(y - b) < 1.64 for a, b in kept):
            kept.append((x, y))
    return move(rows, kept, item["dx"], item["dy"])


def rear(org, rows, actual):
    # Allocate one handoff per independently connected, exposed service rail.
    anchors = org["entrances"]
    waste = next((a for a in anchors if a["role"] == "waste"), None)
    if not waste:
        return
    ids = {r["id"] for r in rows if r.get("zone") == "back" and r["kind"] == "corridor"}
    if not ids:
        return
    net = nx.Graph()
    net.add_nodes_from(sorted(ids))
    mass = sh.union_all([sh.box(*r["box"]) for r in rows])
    if mass.geom_type != "Polygon":
        raise ValueError("Detached")
    exposed = {}
    for wall in network(rows):
        keys = wall["spaces"]
        if wall["length"] < 1.7 or not set(keys) <= ids:
            continue
        if len(keys) == 2:
            net.add_edge(*keys)
        elif wall["length"] >= 2.65 and mass.exterior.covers(sh.LineString(wall["axis"])):
            exposed[keys[0]] = sh.LineString(wall["axis"]).centroid
    used = {a.get("first") for a in anchors}
    dirty = {r["via"] for r in rows if r["kind"] == "waste_handling" and r.get("via") in ids}
    groups = []
    for comp in nx.connected_components(net):
        if not comp & dirty:
            continue
        faces = sorted(
            (k for k in comp if k in exposed and k not in used and k.endswith((":rail", ":side"))),
            key=lambda k: (not k.endswith(":rail"), exposed[k].distance(sh.Point(waste["point"])), k),
        )
        if faces:
            groups.append(faces)
    groups.sort(key=lambda g: (not g[0].endswith(":rail"), exposed[g[0]].distance(sh.Point(waste["point"]))))
    if groups and not waste.get("first"):
        actual[waste["id"]] = groups[0][0]
        used.add(groups[0][0])
    for group in groups[1:]:
        used.add(group[0])
    staff = next((a for a in anchors if a["role"] == "staff"), None)
    options = [k for k in exposed if k.endswith((":rail", ":side")) and k not in used]
    if staff and options and not staff.get("first"):
        actual[staff["id"]] = min(options, key=lambda k: exposed[k].distance(sh.Point(staff["point"])))
    for i, group in enumerate(groups[1:]):
        key = "service-out-" + str(i)
        if any(a["id"] == key for a in anchors):
            raise ValueError("Door id collision")
        anchors.append(
            {
                "id": key,
                "role": "waste",
                "point": waste["point"],
                "first": group[0],
                "shared_site_gate": waste.get("shared_site_gate", waste["id"]),
                "proposed": True,
            }
        )
        org["proposed"].append(key)


def unchanged(original, case, org):
    errors = []
    for k in (
        "vertical",
        "hospital",
        "allocation",
        "inferred",
        "load",
        "acute",
        "inpatient",
        "compact",
        "positioning",
    ):
        if case[k] != original[k]:
            errors.append("changed:" + k)
    if original.get("basis") != case.get("basis"):
        errors.append("changed:basis")
    expected = intent(original, org["weights"])
    if any(org[k] != v for k, v in expected.items() if k not in ("entrances", "proposed")):
        errors.append("changed:topology")
    site = case["project"]["layout_site"]
    actual = site["entrance_anchors"]
    if (
        len(actual) != len(org["entrances"])
        or org["entrances"][: len(expected["entrances"])] != expected["entrances"]
    ):
        errors.append("changed:entry_count")
    for a, b in zip(org["entrances"], actual):
        if (
            a | {"first": b.get("first")} != b | {"first": b.get("first")}
            or "first" in a
            and a["first"] != b.get("first")
        ):
            errors.append("changed:anchor/" + a["id"])
    if org["proposed"] != expected["proposed"] + [a["id"] for a in actual[len(expected["entrances"]) :]]:
        errors.append("changed:proposals")
    points = {a["id"]: a["point"] for a in original["project"]["layout_site"]["entrance_anchors"]}
    for a in actual[len(expected["entrances"]) :]:
        if (
            not a.get("proposed")
            or a["role"] != "waste"
            or points.get(a.get("shared_site_gate")) != a["point"]
        ):
            errors.append("invalid_extra_gate")
    revised = site | {"entrance_anchors": original["project"]["layout_site"]["entrance_anchors"]}
    return errors + brief_issues(original, case | {"project": case["project"] | {"layout_site": revised}})


def check(approved, c, org, p):
    errors = unchanged(approved, c, org)
    if p["project"] != c["project"]:
        errors.append("changed:project")
    expected = scheme(intent(approved, org["weights"]))
    assigned = {}
    rear(expected, p["rooms"], assigned)
    if expected != org:
        errors.append("changed:service_contract")
    if any(
        assigned.get(t["id"], t.get("first")) != t.get("first")
        for t in c["project"]["layout_site"]["entrance_anchors"]
    ):
        errors.append("changed:service_face")
    report = audit(c, p)
    frame = inspect(c, p, report)
    errors.extend(frame["issues"])
    if not errors and (frame["metrics"].get("grid_mode") != "joint" or not (frame["ok"] and report["ok"])):
        errors.append("unchecked_geometry")
    paths = {}
    if not errors:
        paths = clearance_paths(p, report)
        errors.extend(paths["issues"])
    result = {
        "case": c,
        "plan": p,
        "organization": org,
        "report": report,
        "check": frame,
        "clearance": paths,
        "issues": errors,
    }
    if not errors:
        result["review"] = examine(result)
        errors.extend(result["review"]["issues"])
    result["ok"] = not errors
    return result


def controlled(p):
    """A staff-only alternate entrance for nursing and therapy, subject to real sliding clearance."""
    rooms = {r["id"]: r for r in p["rooms"]}
    posts = sh.union_all([sh.box(*z["box"]) for z in p["grid"]["columns"]])
    for w in p["walls"]:
        if len(w["spaces"]) != 2 or w["length"] < 2.8:
            continue
        a, b = sorted(w["spaces"], key=lambda k: rooms[k].get("zone") == "back")
        if rooms[a].get("use") not in ("nursing", "therapy") or b != rooms[a]["group"] + ":side":
            continue
        fixtures = [f for f in p["furniture"] if f["room_id"] in (a, b)]
        doors = [d for d in p["doors"] if {a, b} & set(d["spaces"])]
        # The sliding panel runs on the staff-corridor face, away from the clinical furniture.
        options = [(0.38, False), (w["length"] - 1.58, True)]
        if w["length"] >= 3.62:
            options.extend([((w["length"] - 1.18) * 0.5, j) for j in (True, False)])
        for offset, rev in options:
            d = opening(w, [b, a], "sliding", offset, 1.18, "staff", "B-" + a, rev)
            travel = sh.LineString(d["sliders"][0]["travel"]).buffer(0.07)
            if posts.intersects(travel) or posts.intersects(sh.LineString(d["segment"]).buffer(0.34)):
                continue
            if any(travel.intersects(sh.box(*f["box"])) for f in fixtures):
                continue
            if any(travel.intersects(sh.Polygon(leaf["sweep"])) for q in doors for leaf in q["leaves"]):
                continue
            trial = {"rooms": [rooms[a], rooms[b]], "doors": doors + [d], "furniture": fixtures}
            if clear(trial, 0.9):
                continue
            p["doors"].append(d)
            break
    p["solid"] = solids(p["walls"], p["doors"])


def develop(c, g, item, reverse=()):
    rows, pins = compile_plan(c, g, item, reverse)
    current = certify(c, rows)
    org = scheme(g)
    assignment = {}
    rear(org, rows, assignment)
    current["project"]["layout_site"]["entrance_anchors"] = deepcopy(org["entrances"])
    for a in current["project"]["layout_site"]["entrance_anchors"]:
        if a["id"] in assignment:
            a["first"] = assignment[a["id"]]
    params = {k: item[k] for k in ("turn", "pitch", "dx", "dy", "seed")}
    params.update(form="adaptive", reverse=list(reverse))
    p = arrange(current, rows, pins, params)
    controlled(p)
    p.update(version="Layout17", growth=item)
    for r in p["rooms"]:
        r["function_zone"] = zone(r)
    return current, org, p


def evaluate(c, g, item, reverse=()):
    current, org, p = develop(c, g, item, reverse)
    result = check(c, current, org, p)
    p.update(metrics=result["report"]["metrics"], issues=result["issues"])
    p["digest"] = fingerprint(p)
    return result
