"""Pre-publication readback of complete journeys, service and facade conditions."""

from itertools import pairwise
from statistics import mean
from math import dist
from shapely import LineString, box, union_all
import networkx as nx
from .journeys import journeys, length
from .structure import network
from .site import anchors


def travel(row, historical=False):
    """Use outdoor length only to replay pre-change experiment receipts."""
    return row["indoor"] + (row["outdoor"] if historical else 0)


def inspect(p, o, plan, *, historical=False):
    rooms = p["rooms"]
    stops = []
    for t in p["trips"]:
        for a, b in pairwise(t["stops"]):
            if rooms.get(a, {}).get("kind") == "hall" and b in rooms:
                stops.append(dict(id=f"{a}/{b}", role="from_wait", stops=[a, b]))
    routes, errors = journeys(p | dict(trips=p["trips"] + stops), o, plan)
    if errors:
        return dict(errors=errors), []
    avg = {}
    for role in sorted({t["role"] for t in routes}):
        group = [t for t in routes if t["role"] == role]
        worst = max(group, key=lambda t: travel(t, historical))
        avg[role] = dict(
            mean=round(mean(travel(t, historical) for t in group), 2),
            max=round(travel(worst, historical), 2),
            worst=worst["id"],
        )

    def lines(role):
        return [LineString(t["points"]) for t in routes if t["role"] == role and len(t["points"]) >= 2]

    waste = lines("waste")
    supply = lines("logistics")
    waits = {k for k, r in rooms.items() if r["kind"] == "hall"}
    crosses = [
        t["id"]
        for t in routes
        if t["role"] in ("staff", "logistics", "waste") and (set(t["cells"]) - set(t["stops"])) & waits
    ]
    graph = network(plan)
    faces = {k: box(*r) for k, r in plan["boxes"].items()}
    mass = union_all(list(faces.values()))
    closed = mass.buffer(0.6, join_style="mitre").buffer(-0.6, join_style="mitre")
    gates = {}
    warnings = []
    for d in plan["doors"]:
        if d["kind"] != "entry":
            continue
        k = d["b"][1:]
        target = plan["entries"][k].get("target")
        gates[k] = dict(first=d["a"])
        if historical:
            walk = length(d["path"])
            ratio = walk / max(0.01, dist(d["point"], anchors(p)[d["anchor"]]))
            gates[k].update(m=round(walk, 2), detour=round(ratio, 2))
            if ratio > 1.6:
                warnings.append("绕行 " + k)
        if target and d["a"] != target:
            warnings.append(f"{k} 经{d['a']}转往{target}")
    if crosses:
        warnings.append("工作穿候诊 " + ",".join(crosses))
    gaps = round(closed.difference(mass).area, 2)
    if gaps > 0.1:
        warnings.append("窄凹槽")
    if avg.get("from_wait", {}).get("max", 0) > 15:
        warnings.append("候诊至诊室偏远")
    overlap = sum(a.intersection(b).length > 0.1 for a in waste for b in supply)
    if overlap:
        warnings.append("污物与物资共段")
    contacts = {
        k: h
        for k, h in plan["access"].items()
        if rooms[k]["kind"] == "consultation" and h in waits and rooms[h]["service"] == rooms[k]["service"]
    }
    clinics = [k for k, r in rooms.items() if r["kind"] == "consultation"]
    if len(contacts) < len(clinics):
        warnings.append("部分诊室未直连本科候诊")

    def repeats(t):
        connections = [i for i in t["doors"] if plan["doors"][i]["kind"] == "open"]
        return len(connections) - len(set(connections))

    return dict(
        **({} if historical else {"journey_scope": "indoor"}),
        errors=[],
        journeys=avg,
        arrivals=gates,
        warnings=warnings,
        direct_wait=[len(contacts), len(clinics)],
        shared_waste_supply=overlap,
        waste_patient_crossings=sum(a.crosses(b) for a in waste for b in lines("patient")),
        repeat_public_doors=sum(repeats(t) for t in routes if t["role"] == "patient"),
        narrow_recess_m2=gaps,
        concavity_m2=round(mass.convex_hull.area - mass.area, 2),
        public_branches=[k for k, n in graph.degree if n >= 3],
        cycles=len(nx.cycle_basis(graph)),
        outline_corners=len(mass.simplify(0.001).exterior.coords) - 1,
        clinical_facades=sum(faces[k].boundary.intersection(mass.exterior).length >= 1.5 for k in clinics),
        lobby_short=round(
            min(plan["boxes"]["$hall"][i + 2] - plan["boxes"]["$hall"][i] for i in range(2)), 2
        ),
    ), routes[: len(p["trips"])]


def compare_arrivals(p, o, plan, routes, *, historical=False):
    """Counterfactual only. Changing a split assignment requires a new organization."""
    patients = [r for r in routes if r["role"] == "patient" and r["port"] != "main"]
    if not patients:
        return {}
    ids = {r["id"] for r in patients}
    other, errors = journeys(
        p | dict(trips=[t for t in p["trips"] if t["id"] in ids]), o | dict(entries={}), plan
    )
    if errors:
        return dict(errors=errors)
    fallback = {t["id"]: travel(t, historical) for t in other}
    out = {}
    for gate in sorted({r["port"] for r in patients}):
        rows = [r for r in patients if r["port"] == gate]
        out[gate] = dict(
            assigned_m=round(mean(travel(t, historical) for t in rows), 2),
            via_main_m=round(mean(fallback[t["id"]] for t in rows), 2),
        )
    return out
