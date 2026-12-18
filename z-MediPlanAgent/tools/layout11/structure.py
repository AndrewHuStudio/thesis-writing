"""Morphology and use measured on the built portal graph, independent of drawing IDs."""

from collections import Counter, defaultdict
from itertools import combinations
from math import dist
from statistics import mean

import networkx as nx
import shapely as sh

from tools.layout10.routes import TRANSIT, midpoint
from tools.layout_geometry.audit import fingerprint


def profile(plan):
    rooms = {r["id"]: r for r in plan["rooms"]}
    transit = nx.Graph()
    transit.add_nodes_from(k for k, r in rooms.items() if r["kind"] in TRANSIT)
    faces = Counter()
    occupants = defaultdict(list)
    for d in plan["doors"]:
        a, b = d["spaces"]
        if d["kind"] == "window" or b not in rooms:
            continue
        if a in transit and b in transit:
            transit.add_edge(a, b)
        elif a not in transit and not d["id"].startswith("B-"):
            occupants[b].append(a)
            faces[(d["segment"][0][0] == d["segment"][1][0])] += 1
    # Colour refinement over public nodes only. Changing dimensions, room names,
    # service allocation or adding one room door cannot create a new network.
    colour = {k: rooms[k]["kind"] for k in transit}
    for _ in range(len(transit)):
        nxt = {k: fingerprint([colour[k], sorted(colour[v] for v in transit[k])])[:16] for k in transit}
        if len(set(nxt.values())) == len(set(colour.values())):
            colour = nxt
            break
        colour = nxt
    topology = fingerprint(
        [sorted(colour.values()), sorted(sorted([colour[u], colour[v]]) for u, v in transit.edges)]
    )
    direct = same = 0
    loads = []
    for k, patients in occupants.items():
        visits = [p for p in patients if rooms[p]["kind"] == "consultation"]
        loads.append((len(patients), len(visits), transit.degree[k]))
        for p in visits:
            direct += int(rooms[k]["kind"] == "hall" and rooms[k]["group"] == rooms[p]["group"])
            same += int(
                any(
                    rooms[h]["kind"] == "hall" and rooms[h]["group"] == rooms[p]["group"]
                    for h in (k, *transit[k])
                )
            )
    runs = defaultdict(list)
    groups = defaultdict(list)
    masses = []
    for r in rooms.values():
        x, y, u, v = r["box"]
        masses.append(sh.box(x, y, u, v))
        if r["kind"] in TRANSIT:
            continue
        groups[r["group"]].append((midpoint([x, y], [u, v]), r["net"]))
        runs[0, x, u].append((y, v))
        runs[1, y, v].append((x, u))
    lengths = Counter()
    for row in runs.values():
        size = 0
        end = None
        for x, u in sorted(row):
            if end != x and size:
                lengths[size] += 1
                size = 0
            size += 1
            end = u
        lengths[size] += 1
    centers = {
        k: [sum(p[i] * w for p, w in entries) / sum(w for p, w in entries) for i in (0, 1)]
        for k, entries in groups.items()
    }
    shell = sh.union_all(masses)
    diameter = shell.envelope.length / 4
    distances = [round(dist(p, q) / diameter, 3) for p, q in combinations(centers.values(), 2)]
    modules = [s for s in loads if s[0]]
    count = sum(faces.values())
    return {
        "structure": topology,
        "direct_wait": direct,
        "same_wait": same,
        "longest_run": max(lengths, default=0),
        "row6": sum(s * n for s, n in lengths.items() if s >= 6) / (count or 1),
        "cross_axis": min(faces[0], faces[1]) / (count or 1),
        "repeated": 1 - len(set(modules)) / (len(modules) or 1),
        "center_spread": mean(distances) if distances else 0,
        "holes": len(shell.interiors),
        "corners": len(sh.Polygon(shell.exterior).simplify(1e-6).exterior.coords) - 1,
        "box_fill": shell.area / shell.envelope.area,
        "centers": centers,
        "relative_distances": sorted(distances),
        "branch_loads": sorted(modules),
    }


def preference(p):
    m = p["metrics"]
    intent = p["params"]["intent"]
    near = intent.get("near", [])
    centers = m["centers"]
    loss = sum(dist(centers[a], centers[b]) for a, b in near if a in centers and b in centers)
    if intent.get("focus") in centers:
        a, b = centers[intent["focus"]]
        x, y = min(r["box"][0] for r in p["rooms"]), min(r["box"][1] for r in p["rooms"])
        u, v = max(r["box"][2] for r in p["rooms"]), max(r["box"][3] for r in p["rooms"])
        loss += (
            2
            * {
                "east": u - a,
                "west": a - x,
                "north": v - b,
                "south": b - y,
                "center": dist((a, b), ((x + u) / 2, (y + v) / 2)),
            }[intent.get("side", "center")]
        )
    return loss


def value(p):
    m = p["metrics"]
    # Measured train-set medians, see docs/layout11/survey.md. Soft reference only.
    ref = (
        0.87863
        if m["rooms"] < 30
        else 0.90501
        if m["rooms"] <= 60
        else 0.87644
        if m["rooms"] < 150
        else 0.78358
    )
    fraction = m["same_wait"] / max(1, m["clinics"])
    terminals = {d["spaces"][0] for d in p["doors"] if d["id"].startswith("E-")}
    joint_cost = 7 * (len(terminals) >= 2 and not m["cycles"])
    return round(
        m["score"]
        + joint_cost
        + 0.52 * (m["patient_max_m"] or 0)
        + 25 * abs(m["hull_fill"] - ref)
        + 0.4 * m["slit8"]
        + 1.8 * m["steps"]
        + 2 * max(0, m["longest_run"] - 7)
        + 25 * m["row6"]
        + 10 * m["repeated"]
        + 0.35 * m["staff_wait"]
        + 38 * (1 - fraction)
        + preference(p),
        5,
    )
