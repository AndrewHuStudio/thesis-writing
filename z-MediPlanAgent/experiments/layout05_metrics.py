"""Read-only measurements on candidates. These never grant delivery eligibility."""

from collections import Counter
from statistics import median
from time import perf_counter

import networkx as nx
from shapely import union_all
from tools.layout_design import polygon
from tools.layout_geometry.routes import RouteTracer
from tools.layout_quality import equipment_checks


def distribution(values):
    return dict(n=len(values), median=median(values) if values else None, longest=max(values, default=None))


def journeys(project, result, rooms):
    audit = result["audit"]
    tracer = RouteTracer(rooms, {r["id"]: r for r in audit["openings"]})
    graph = nx.Graph()
    graph.add_nodes_from(rooms)
    graph.add_edges_from(
        (d["from_id"], d["to_id"]) for d in audit["openings"] if d["status"] == "valid" and d["to_id"]
    )
    starts = set(audit["entrances"]["valid_exterior_entrance_ids"])
    rows = {r["id"]: r for r in audit["spaces"]}
    assigned = audit["entrances"]["assignments"]
    defaults = {k for k, v in rows.items() if v["type"] in ("corridor", "hall")}
    banned = set(project.get("prohibited_transit", []))
    out = []
    for key in result["furniture"]:
        waits = list(result["waiting"])
        if project.get("waiting_units"):
            waits = [w["hall"] for w in project["waiting_units"] if rows[key]["room_id"] in w["serves"]]
        record = dict(end=key, status="no_designated_waiting")
        if len(waits) != 1:
            out.append(record)
            continue
        wait = waits[0]
        options = (
            [(starts, defaults)]
            if not assigned
            else [
                (a["entrance_ids"], set(a["transit_ids"]))
                for a in assigned
                if {wait, key} <= set(a["reached_ids"])
            ]
        )
        record.update(hall=wait, status="not_witnessed")
        for origins, allowed in options:
            for start in sorted(origins):
                lengths = []
                routes = []
                for a, b in ((start, wait), (wait, key), (key, start)):
                    sub = graph.subgraph((allowed - banned) | {a, b})
                    if not nx.has_path(sub, a, b):
                        break
                    path = nx.shortest_path(sub, a, b)
                    trace = tracer.trace(path)
                    if (
                        tracer.trace(path, minimum_width=1.2)["status"] != "realized"
                        or trace["status"] != "realized"
                    ):
                        break
                    lengths.append(trace["length_m"])
                    routes.append(path)
                if len(lengths) == 3 and sum(lengths) < record.get("length_m", float("inf")):
                    record.update(
                        start=start, status="witnessed", routes=routes, legs_m=lengths, length_m=sum(lengths)
                    )
        out.append(record)
    return dict(
        sequence="entry-wait-consult-exit, indoor representative points",
        lengths_m=distribution([r["length_m"] for r in out if "length_m" in r]),
        records=out,
    )


def qualities(floor, result, project):
    started = perf_counter()
    audit = result["audit"]
    spaces = audit["spaces"]
    rooms = {r["id"]: polygon(r) for r in floor["spaces"]}
    union = union_all(list(rooms.values()))
    circulation = union_all([rooms[r["id"]] for r in spaces if r["type"] in ("entrance", "corridor")])
    envelope = union_all([polygon(r) for r in floor["site"]["buildable_areas"]])
    fixed = union_all([polygon(r) for r in project.get("fixed_objects", [])])
    net = [r for r in spaces if r["room_id"]]
    ratios = {r["id"]: r["enclosing_long_m"] / r["enclosing_short_m"] for r in net}
    access = [r for r in audit["access"] if r["kind"] == "access"]
    uses = equipment_checks(floor, result)
    units = {r["hall"]: r for r in project.get("waiting_units", [])}
    routes = audit["circulation"]
    return dict(
        instances=len(rooms),
        geometry=audit["status"],
        eligible=result["summary"]["eligible"],
        blocks=result["summary"]["blocks"],
        occupied_m2=union.area,
        net_m2=sum(r["area_m2"] for r in net),
        net_max_delta=max((abs(r["area_deviation_m2"]) for r in net), default=None),
        outside_m2=(union - envelope).area,
        overlap_m2=max(0, sum(g.area for g in rooms.values()) - union.area),
        fixed_m2=(union & fixed).area,
        components=len(getattr(union, "geoms", [union])),
        doors=[sum(d["status"] == "valid" for d in audit["openings"]), len(audit["openings"])],
        direct=[sum(r["status"] == "realized" for r in access), len(access)],
        assignments=audit["entrances"],
        transit_failed=[b for b in result["summary"]["blocks"] if b[0] == "transit"],
        flows={
            kind: dict(Counter(r["status"] for r in routes if r["kind"] == kind))
            for kind in sorted({r["kind"] for r in routes})
        },
        paths_m=distribution([r["length_m"] for r in routes if r["status"] == "realized"]),
        traffic_share=circulation.area / union.area,
        aspect_max=max(ratios.values(), default=None),
        aspect_above_3=[k for k, v in ratios.items() if v > 3],
        waiting={
            k: dict(
                seats=len(w["seats"]),
                minimum=units.get(k, {}).get("minimum_seats", project.get("minimum_waiting_seats", 0)),
                center=list(rooms[k].centroid.coords[0]),
            )
            for k, w in result["waiting"].items()
        },
        consultation={k: bool(v) for k, v in result["furniture"].items()},
        equipment=uses,
        journey=journeys(project, result, rooms),
        unverified=result["summary"]["unverified"],
        diagnostics_s=perf_counter() - started,
    )
