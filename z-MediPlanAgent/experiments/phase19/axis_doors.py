"""Reconstruct the 1.9 door convention only for archived drawings."""

import networkx as nx
from layout_engine.openings import common, BACK, gate_factory, prepare
from layout_engine.packing import Conflict


def detail(project, org, plan, pitch, previous):
    footprint, fit, join = prepare(project, org, plan, pitch, previous)
    boxes, kinds, doors = plan["boxes"], plan["kinds"], plan["doors"]
    for a, b in org["direct"]:
        join(a, b, "direct")
    for k, h in plan["access"].items():
        room = project["rooms"][k]
        if room["kind"] not in BACK:
            if room["kind"] in {"pharmacy_counter", "registration"}:
                join(k, h, "window", 1.5 if room["kind"] == "pharmacy_counter" else 1.2)
            else:
                join(k, h, "public", 1.2 if room["kind"] == "hall" else 1.1)
        if room["kind"] in BACK or room["kind"] in {
            "pharmacy_counter",
            "consultation",
            "examination",
            "treatment",
            "triage",
            "registration",
            "service",
            "vertical_core",
        }:
            possible = [
                (wall[3] - wall[2], n)
                for n, rect in boxes.items()
                if kinds[n] == "staff"
                and (wall := common(rect, boxes[k]))
                and n.startswith(("$rear:", "$last:"))
            ]
            if not possible:
                raise Conflict("no staff face", k)
            join(k, max(possible)[1], "staff")
            if kinds[h] == "staff":
                join(k, h, "staff")
    corridors = [k for k in boxes if kinds[k] != "room"]
    for i, a in enumerate(corridors):
        for b in corridors[i + 1 :]:
            wall = common(boxes[a], boxes[b])
            if not wall:
                continue
            cat = {kinds[a], kinds[b]}
            if cat == {"staff", "public"}:
                if {a, b} == {"$back", "$street"}:
                    join(a, b, "staff", 1.4)
                continue
            if "public" in cat and "cross" in cat and plan["groups"].get(a, plan["groups"].get(b)) is None:
                continue
            size = wall[3] - wall[2]
            if size < 1.5:
                continue
            width = round(min(2.8 if cat == {"public"} else 1.75, size - 0.45), 2)
            for w in [width, 1.4, 1.1]:
                if w > width:
                    continue
                try:
                    fit(a, b, wall, "open", w)
                    break
                except Conflict:
                    continue
    # A failed junction is a grid conflict. Do not proceed with an isolated aisle or service hall.
    circulation = nx.Graph()
    circulation.add_nodes_from(corridors)
    circulation.add_edges_from(
        (d["a"], d["b"]) for d in doors if d["a"] in circulation and d["b"] in circulation
    )
    for label, allowed, start in (
        ("public", {"public", "cross"}, "$vest"),
        ("staff", {"staff", "cross"}, "$back"),
    ):
        graph = circulation.subgraph([k for k in corridors if kinds[k] in allowed])
        missing = sorted(set(graph) - nx.node_connected_component(graph, start))
        if missing:
            raise Conflict("column or opening conflict", label, *missing)
    gate = gate_factory(project, plan, footprint, fit)
    historical_gates(project, org, plan, gate, corridors)


def historical_gates(project, org, plan, gate, corridors):
    kinds = plan["kinds"]
    doors = plan["doors"]
    gate("main", org["main"], ["$vest"], 2.4)
    for group, key in plan["frame"]["entries"].items():
        gate("split:" + group, key, ["$end:" + group], 1.6)
    service = [k for k in corridors if kinds[k] == "staff"]
    gate("staff", org["staff"], service, 1.4)
    # Prefer an outside door on the generating gallery. A shared landing still counts as a conflict.
    outlets = [k for k in service if k != plan["entries"]["staff"]["space"]] or service
    trips = [t for t in project["trips"] if t["role"] == "waste"]
    plan["disposal"] = {}
    for i, t in enumerate(trips or [None]):
        key = "waste" if i == 0 else f"waste:{i + 1}"
        source = next((k for k in t["stops"] if k != "@"), None) if t else None
        door = next((d for d in doors if d["a"] == source and d["kind"] == "staff"), None)
        affected = [door["b"]] if door and door["b"] in outlets else []
        try:
            gate(key, org["waste"], affected, 1.3, door["point"] if door else None)
        except Conflict:
            if i:
                key = "waste"
            else:
                gate(key, org["waste"], outlets, 1.3, door["point"] if door else None)
        if t:
            plan["disposal"][t["id"]] = key
