"""A separate reader of published polygons & doors. No access to placement or rank functions."""

from collections import Counter, defaultdict
from statistics import median
from math import log2

import networkx as nx
from shapely import Polygon, LineString, union_all


def rects(rows):
    return {r["id"]: Polygon(r["polygon"]["exterior"], r["polygon"]["holes"]) for r in rows}


def fronts(shapes, doors, rooms):
    # Merge door-bearing room fronts regardless of the identity/segmentation of traffic nodes.
    groups = defaultdict(list)
    depths = {}
    orientation = {}
    for d in doors:
        for k in (d["from_id"], d["to_id"]):
            if k not in rooms:
                continue
            a, b, c, e = shapes[k].bounds
            (x, y), (u, v) = d["segment"]
            if x == u and x in (a, c):
                side = "W" if x == a else "E"
                groups[(side, x)].append((b, e, k))
                depths[k] = round(c - a, 3)
            elif y == v and y in (b, e):
                side = "S" if y == b else "N"
                groups[(side, y)].append((a, c, k))
                depths[k] = round(e - b, 3)
            else:
                raise AssertionError((k, d))
            orientation[k] = side
    assert set(depths) == set(rooms)
    chains = []
    for key, spans in groups.items():
        end = None
        for a, b, k in sorted(spans):
            if end is None or a - end > 1.2 + 1e-6:
                chains.append([])
            chains[-1].append(k)
            end = b
    return sorted(chains, key=len, reverse=True), depths, orientation


def entropy(series):
    counts = Counter(series)
    return round(-sum(v / len(series) * log2(v / len(series)) for v in counts.values()), 4)


def measure(case, record):
    f = record["floor"]
    shapes = rects(f["spaces"])
    p, b = case["project"], case["brief"]
    types = {r["id"]: r["semantics"]["type"] for r in record["topology"]["instances"]}
    expected = {
        f"brief:{r['id']}:{i + 1}": r["unit_net_m2"]["value"]
        for r in b["rooms"]
        for i in range(r["count"]["value"])
    }
    assert expected.keys() == {r["id"] for r in f["spaces"] if r.get("room_id")}
    assert all(abs(shapes[k].area - v) <= 0.005 for k, v in expected.items())
    assert all(g.is_valid and g.area > 0 for g in shapes.values())
    mass = union_all(list(shapes.values()))
    assert abs(sum(g.area for g in shapes.values()) - mass.area) < 1e-6
    assert (
        union_all(
            [
                Polygon(z["polygon"]["exterior"], z["polygon"]["holes"])
                for z in p["layout_site"]["buildable_areas"]
            ]
        )
        .buffer(1e-6)
        .covers(mass)
    )
    for obj in p.get("fixed_objects", []):
        assert (Polygon(obj["polygon"]["exterior"], obj["polygon"]["holes"]) & mass).area < 1e-6
    graph = nx.Graph()
    graph.add_nodes_from(shapes)
    for d in f["openings"]:
        a, c = d["from_id"], d["to_id"]
        line = LineString(d["segment"])
        assert line.length >= 1.2 - 1e-6 and shapes[a].boundary.covers(line)
        if c:
            assert shapes[c].boundary.covers(line)
            graph.add_edge(a, c)
        else:
            assert mass.exterior.covers(line)
    assert nx.is_connected(graph)
    physical = {k for k in expected if types[k] != "hall"}
    clinical = {k for k in expected if types[k] == "consultation"}
    lines, depths, orientation = fronts(shapes, f["openings"], physical)
    clinic_lines, _, _ = fronts(shapes, f["openings"], clinical)
    assert all(3.35 <= round(shapes[k].area / depths[k], 3) and depths[k] >= 4.2 for k in clinical)
    patient = next(a for a in record["topology"]["entrance_assignments"] if a["id"] == "patients")
    entry = patient["entrance_node_ids"][0]
    origin = next(k for k in graph if k.startswith("topology:" + entry + ":"))
    via = {k for k in graph if k.split(":")[1] in patient["transit_node_ids"]}
    chairs = [k for k, t in types.items() if t == "nurse_station"]
    multiple = {}
    for k in clinical:
        assert nx.has_path(graph.subgraph(via | {k, origin}), k, origin)
    for unit in p.get("waiting_units") or record.get("units", []):
        hall = unit["hall"]
        keys = {k for k in clinical if k.split(":")[1] in unit["serves"]}
        if hall in p["joint_program"].get("mandatory_halls", []):
            assert all(
                not nx.has_path(graph.subgraph(via - {hall} | {k, origin}), k, origin) for k in keys
            )
        footprint = union_all([shapes[k] for k in keys | {hall}])
        multiple[hall] = dict(
            n=len(keys),
            coverage=footprint.area / footprint.convex_hull.area,
            faces=len({orientation[k] for k in keys}),
            shared_nurse=any(graph.has_edge(hall, n) for n in chairs),
            largest=max(len(set(s) & keys) for s in clinic_lines),
        )
    contact = Counter()
    for i, k in enumerate(sorted(physical)):
        for other in sorted(physical)[i + 1 :]:
            if (shapes[k].boundary & shapes[other].boundary).length >= 1.2 - 1e-6:
                contact.update([k, other])

    def share(keys):
        return round(len(set(keys)) / len(physical), 4)

    return dict(
        rooms=len(physical),
        longest=len(lines[0]),
        clinic_longest=len(clinic_lines[0]),
        row4=share(k for v in lines if len(v) >= 4 for k in v),
        row6=share(k for v in lines if len(v) >= 6 for k in v),
        depth_entropy=entropy([round(d * 2) / 2 for d in depths.values()]),
        third=share(k for k, v in contact.items() if v >= 3),
        orientation_entropy=entropy(list(orientation.values())),
        external=round(
            sum((shapes[k].boundary & mass.exterior).length >= 1.8 - 1e-7 for k in clinical)
            / len(clinical),
            4,
        ),
        density=round(mass.area / mass.envelope.area, 4),
        clinical_coverage=round(median([r["coverage"] for r in multiple.values()]), 4),
        mean_faces=round(sum(r["faces"] for r in multiple.values()) / len(multiple), 3),
        nurses=sum(r["shared_nurse"] for r in multiple.values()),
        units=multiple,
        runs=[r for r in lines if len(r) >= 3],
        graph_cycles=len(nx.cycle_basis(graph)),
    )
