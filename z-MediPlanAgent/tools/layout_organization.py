"""Bounded site-first search. Emit geometry for existing instances and access edges only."""

from collections import Counter, deque
from time import perf_counter

import shapely as sh
from shapely import box
from shapely.affinity import scale

from core.tools import ToolError
from tools.layout_contract import INPUT_FIELDS
from tools.layout_design import feasibility, identify, polygon, polygon_data
from tools.layout_embedding import nonplanar_witness
from tools.layout_generation import place_door, straight_segments
from tools.layout_regions import (
    AXES,
    lattice,
    offset,
    overlap,
    place_entries,
    proposals,
    square,
    structure,
    unsupported,
)
from tools.layout_use import room_witnesses


def direction(combo):
    axes = {o.axis for o in combo}
    if len(axes) == 1:
        return "parallel"
    if any((y, -x) in axes for x, y in axes):
        return "transverse"
    return "opposed"


def combinations(groups):
    """Interleave directions, avoiding a budget consumed by variants of the first group."""
    counts = Counter()
    best = {}
    groups = sorted(groups.items(), key=lambda item: len(item[1]))

    def search(i, chosen, cost):
        if i == len(groups):
            name = direction(chosen)
            counts[name] += 1
            best.setdefault(name, []).append((cost, dict(zip((k for k, _ in groups), chosen))))
            return
        for option in groups[i][1]:
            if counts["tested"] >= 6000 or counts["partial_checks"] >= 250000:
                return
            counts["partial_checks"] += 1
            if any(
                overlap(option.region, g.region)
                or overlap(square(option.at), g.region)
                or overlap(square(g.at), option.region)
                for g in chosen
            ):
                continue
            if i == len(groups) - 1:
                counts["tested"] += 1
            search(i + 1, chosen + [option], cost + option.score)

    search(0, [], 0)
    for candidates in best.values():
        candidates.sort(key=lambda pair: pair[0])
    return counts, best


def connect(grid, terminals, obstacles):
    """Grow a rectilinear tree in unoccupied cells. Each step sweeps a full 3m square."""
    free = {p for p in grid if not any(overlap(square(p), r) for r in obstacles)}
    if not set(terminals) <= free:
        return None
    tree = {terminals[0]}
    paths = []
    for target in terminals[1:]:
        queue = deque([target])
        parent = {target: None}
        while queue:
            p = queue.popleft()
            if p in tree:
                break
            for axis in AXES:
                q = offset(p, axis, 1)
                if q in free and q not in parent:
                    parent[q] = p
                    queue.append(q)
        else:
            return None
        line = []
        while p is not None:
            tree.add(p)
            line.append(p)
            p = parent[p]
        paths.append(line)
    shape = sh.union_all([box(*square(p)) for p in sorted(tree)]).simplify(0)
    if shape.geom_type != "Polygon" or not shape.is_valid:
        return None
    return shape, paths


def build(prepared, rows, graph, geometry, doors):
    for a, b in sorted(graph.edges()):
        shared = geometry[a].boundary.intersection(geometry[b].boundary)
        wall = scale(shared, xfact=1000, yfact=1000, origin=(0, 0))
        opening = place_door(straight_segments(wall), 1200)
        if not opening:
            unsupported("No 1.2m opening on required interface", a, b)
        doors.append(dict(from_id=a, to_id=b, segment=[[x / 1000, y / 1000] for x, y in opening]))
    layout = {k: prepared[k] for k in INPUT_FIELDS}
    layout.update(
        schema_version=1,
        geometry_review="unverified",
        openings=doors,
        spaces=[
            dict(id=k, room_id=rows[k]["room_id"], polygon=polygon_data(geometry[k])) for k in sorted(rows)
        ],
    )
    types = {k: v["semantics"]["type"] for k, v in rows.items()}
    original = identify(layout)
    final, _, moves = room_witnesses(original, types, move=True)
    return final, moves


def alternatives(prepared, project, limit):
    started = perf_counter()
    if failure := feasibility(prepared, project):
        return [], failure
    topology = prepared["spatial_topology"]
    site = prepared["site"]
    areas = {v["id"]: v["unit_net_m2"]["value"] for v in prepared["design_brief"]["rooms"]}
    envelope = sh.union_all([polygon(a) for a in site["buildable_areas"]])
    anchors = {r["id"]: r["point"] for r in site["entrance_anchors"]}
    journal = dict(regions=[], routing=[])
    try:
        rows, graph, main, entries, branches = structure(topology, project)
        grid = lattice(envelope)
        if not grid:
            unsupported("No full-width circulation cell in the usable envelope")
        entrance, ports, external = place_entries(anchors, entries, grid)
        options = {
            w.corridor: proposals(w, rows, areas, envelope, grid, ports, entrance, journal["regions"])
            for w in branches
        }
    except ToolError as exc:
        from tools.layout_embedding import formal_graph

        if len(topology["instances"]) <= 60 and (witness := nonplanar_witness(formal_graph(topology))):
            return [], dict(status="topology_conflict", witness=witness)
        return [], dict(status="unsupported", reason=str(exc), ids=exc.affected_entities)
    counts, search = combinations(options)
    journal["combinations"] = dict(counts)
    results = []
    per_direction = 48 // max(1, len(search))
    for name, choices in sorted(search.items(), key=lambda pair: pair[1][0][0]):
        if len(results) == limit:
            break
        for cost, placement in choices[:per_direction]:
            geometry = entrance.copy()
            docks = list(ports.values())
            zones = {}
            for k, p in placement.items():
                geometry.update(p.geometry())
                docks.append(p.at)
                zones[k] = dict(
                    box=p.region, direction=p.axis, depth=p.depth, port=p.at, allocation=p.allocation
                )
            attempt = dict(direction=name, ports=docks, estimated_cost=round(cost, 2))
            journal["routing"].append(attempt)
            routed = connect(grid, docks, [g.bounds for g in geometry.values()])
            if not routed:
                attempt.update(reason="disconnected_at_3m", groups=list(placement))
                continue
            geometry[main], paths = routed
            try:
                layout, moves = build(prepared, rows, graph, geometry, list(external))
            except ToolError as exc:
                attempt.update(reason=str(exc), ids=exc.affected_entities)
                continue
            attempt.update(status="generated")
            results.append(
                (
                    layout,
                    dict(
                        status="generated",
                        organization=name,
                        main=main,
                        regions=zones,
                        centerlines=paths,
                        moved_openings=moves,
                    ),
                )
            )
            break
    journal.update(status="generated" if results else "search_miss", solve_s=perf_counter() - started)
    if not results:
        journal["reason"] = "No connected branch allocation within placement and routing limits"
        journal["affected"] = list(options)
    return results, journal
