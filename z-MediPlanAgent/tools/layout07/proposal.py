"""Convert tentative interfaces into a v4 trial and recompute geometry after Topology approval."""

from copy import deepcopy
from itertools import product

import networkx as nx
from shapely import box, union_all, Polygon
from core.artifacts import validate_value
from core.tools import ToolError
from tools.layout_design import Snapshot, project_input, feasibility, polygon
from tools.layout_embedding import formal_graph
from tools.layout_organization import build
from tools.layout_quality import assess, equipment_checks
from tools.layout_journeys import service
from tools.publish_topology import build_topology
from tools.space_instances import expand_instances
from tools.spatial_topology import COLLECTIONS, SPATIAL_TOPOLOGY


def patch_for(trial, entry, rooms, brief):
    info = {r.node: r.kind for r in rooms}
    entrance = entry["id"].split(":")[1]
    groups = {g["id"]: g["name"] for g in brief["groups"]}
    rows = {r["id"]: r for r in brief["rooms"]}
    graph = nx.Graph(trial.links)
    extra = {entrance: ("门诊入口", "entrance", "arrival"), "main": ("公共分流厅", "corridor", "arrival")}
    for unit in trial.units:
        k = "branch_" + unit.key
        if k not in trial.merged:
            extra[k] = (groups[unit.key] + "区廊", "corridor", unit.key)
    if set(extra) & (rows.keys() | groups.keys()) or "arrival" in groups:
        raise ToolError("unsupported", "Public node ID collides with programme")
    nodes = []
    flows = []
    basis = ["organization"]
    for k in sorted(extra.keys() | rows.keys()):
        if k in rows:
            r = rows[k]
            name, kind, g = r["name"], info[k], r["group_id"]
            flow_kind = (
                "patient"
                if kind
                in (
                    "consultation",
                    "hall",
                    "registration",
                    "pharmacy",
                    "pharmacy_counter",
                    "examination",
                    "imaging",
                    "toilet",
                )
                else "staff"
            )
            flows.append(
                dict(
                    id=f"trip{len(flows)}",
                    kind=flow_kind,
                    route=nx.shortest_path(graph, entrance, k),
                    description="入口至功能空间，分厅就诊另核完整往返",
                    basis_ids=basis,
                )
            )
        else:
            name, kind, g = extra[k]
        nodes.append(
            dict(
                id=k,
                name=name,
                room_id=k if k in rows else None,
                group_id=g,
                quantity=rows[k]["count"]["value"] if k in rows else 1,
                semantics=dict(
                    type=kind,
                    level="open_space" if kind in ("hall", "entrance", "corridor") else "room",
                    known="unknown",
                    scope="outpatient",
                    functional_zone="unknown",
                ),
                basis_ids=basis,
            )
        )
    halls = [k for k in rows if info[k] == "hall"]
    return dict(
        nodes=nodes,
        summary="联合试排，按分厅服务和入口授权核查",
        open_questions=[],
        relations=[
            dict(id=f"edge{i}", kind="access", from_id=a, to_id=b, via_ids=[], basis_ids=basis)
            for i, (a, b) in enumerate(trial.links)
        ],
        groups=[
            dict(id=k, name=name, basis_ids=basis) for k, name in (groups | {"arrival": "公共到达"}).items()
        ],
        circulation=flows,
        constraints=[],
        basis=[dict(id=basis[0], kind="design_judgment", reference=None, statement="联合试排建议")],
        entrance_assignments=[
            dict(
                id="patients",
                entrance_node_ids=[entrance],
                target_node_ids=sorted(rows),
                transit_node_ids=sorted((extra.keys() - {entrance}) | set(halls)),
                basis_ids=basis,
            )
        ],
    )


def revise(patch, old, decision, brief_rev, read):
    patch = deepcopy(patch)
    patch["basis"][0]["statement"] = decision
    for c in COLLECTIONS:
        removed = {r["id"] for r in old.get(c, [])} - {r["id"] for r in patch[c]}
        if removed:
            patch["remove_" + c + "_ids"] = sorted(removed)
    instances = expand_instances(patch["nodes"], old)["instances"]
    patch["instance_plan"] = instance_plan(patch, instances)
    return build_topology(dict(brief_revision=brief_rev, patch=patch), read)


def instance_plan(patch, instances):
    ids = {}
    for row in instances:
        ids.setdefault(row["node_id"], []).append(row["id"])
    return dict(
        relations=[
            dict(from_id=a, to_id=b, kind="access")
            for e in patch["relations"]
            for a, b in product(ids[e["from_id"]], ids[e["to_id"]])
        ],
        circulation=[
            dict(flow_id=f["id"], route=list(path))
            for f in patch["circulation"]
            for path in product(*(ids[k] for k in f["route"]))
        ],
        via=[],
        blocking_questions=[],
    )


def expand_faces(layout, geometry, types):
    """For a corner contact, test other shared faces with the actual furniture solver."""
    from shapely import LineString
    from tools.layout_use import clinical

    moved = []
    for d in layout["openings"]:
        a, b = d["from_id"], d["to_id"]
        if types.get(b) == "consultation":
            a, b = b, a
        if types.get(a) != "consultation" or types.get(b) != "corridor":
            continue
        edges = geometry[a].boundary.intersection(geometry[b].boundary)
        if edges.geom_type != "MultiLineString" or clinical(geometry[a], [d], types[a], False):
            continue
        for wall in edges.geoms:
            if wall.length < 1.2 - 1e-7:
                continue
            placement = clinical(geometry[a], [d | dict(segment=list(wall.coords))], types[a], True)
            if placement and wall.covers(LineString(placement["openings"][d["id"]])):
                d["segment"] = placement["openings"][d["id"]]
                moved.append(d["id"])
                break
    return moved


def generate(read, pins, proposal):
    snapshot = Snapshot(read)
    request, prepared, project = project_input(snapshot, pins)
    district = proposal.get("exteriors") and project.get("joint_program", {}).get("engine") == "district"
    limit = 320 if district else 60
    if failure := feasibility(prepared, project, instance_limit=limit):
        raise ToolError(failure["status"], str(failure))
    topo = prepared["spatial_topology"]
    rows = {r["id"]: r for r in topo["instances"]}
    geometry = {}
    for k, row in rows.items():
        slot = k if row["room_id"] else row["node_id"]
        geometry[k] = (
            box(*proposal["boxes"][slot])
            if slot in proposal["boxes"]
            else polygon(proposal["unions"][slot])
        )
    entry = prepared["site"]["entrance_anchors"][0]["id"]
    exteriors = proposal.get("exteriors") or {entry: proposal["outside"]}
    doors = [dict(from_id=k, to_id=None, segment=v) for k, v in sorted(exteriors.items())]
    layout, moves = build(prepared, rows, formal_graph(topo), geometry, doors)
    moves += expand_faces(layout, geometry, {k: v["semantics"]["type"] for k, v in rows.items()})
    if district and project["joint_program"].get("generator") in ("layout08", "layout09"):
        from tools.layout08.portals import seat_halls
        # project_input already resolved hall_minima on a private copy.
        units = project["waiting_units"]
        moves += seat_halls(layout, geometry, {k: v["semantics"]["type"] for k, v in rows.items()}, units)
    return snapshot, request, project, layout, moves


def assess_trial(project, brief, pins, trial, entry, rooms):
    proposed = patch_for(trial, entry, rooms, brief)
    state = dict(
        project=(pins["project_revision"], project),
        design_brief=(pins["brief_revision"], brief),
        spatial_topology=(0, None),
    )

    def read(keys):
        return {k: state[k] for k in keys}

    topo = revise(proposed, {}, "联合试排建议", pins["brief_revision"], read)
    validate_value("spatial_topology", SPATIAL_TOPOLOGY, topo, read)
    state["spatial_topology"] = (1, topo)
    from tools.layout_design import polygon_data

    shapes = trial.shapes
    record = dict(
        patch=proposed,
        boxes={k: list(s.bounds) for k, s in shapes.items() if s.equals(s.envelope)},
        unions={k: dict(polygon=polygon_data(s)) for k, s in shapes.items() if not s.equals(s.envelope)},
        outside=trial.outside,
    )
    snapshot, _, _, layout, _ = generate(read, pins | {"topology_revision": 1}, record)
    criteria = project.get("layout_criteria", [])
    report = assess(snapshot, layout, criteria)
    if not report["summary"]["eligible"]:
        return None, report["summary"]["blocks"]
    journeys = service(layout, report, project)
    if journeys["complete"] != journeys["requested"]:
        return None, ["incomplete_service"]
    graph = formal_graph(topo)
    required = project["joint_program"].get("mandatory_halls", [])
    through = sum(
        not nx.has_path(nx.restricted_view(graph, [r["hall"]], []), r["start"], r["clinic"])
        for r in journeys["records"]
    )
    for r in journeys["records"]:
        if r["hall"] in required and nx.has_path(
            nx.restricted_view(graph, [r["hall"]], []), r["start"], r["clinic"]
        ):
            return None, ["bypassed_mandatory_waiting", r["hall"], r["clinic"]]
    metrics = quality(layout, report, journeys, graph, project)
    if metrics["extended"] and metrics["extended"]["complete"] != metrics["clinics"]:
        return None, ["incomplete_extended_journey"]
    metrics.update(
        through=through,
        mode={u.key: u.mode for u in trial.units},
        depth={u.key: u.depth for u in trial.units},
        faces=dict(zip([u.key for u in trial.units], trial.faces)),
        front=trial.moved,
        merged=trial.merged,
        instances=len(graph),
        direct_hall=sum(u.direct for u in trial.units),
    )
    record["metrics"] = metrics
    return record, []


def quality(layout, report, journeys, graph, project):
    from .trips import extended

    rooms = {r["id"]: polygon(r) for r in layout["spaces"]}
    footprint = union_all(list(rooms.values()))
    outer = Polygon(footprint.exterior)
    lengths = [r["length_m"] for r in journeys["records"]]
    equipment = equipment_checks(layout, report)
    measures = {
        k: round(journeys[k], 4) for k in ("longest_m", "median_m", "traffic_share", "exterior_approach_m")
    }
    wall = sum((rooms[k].boundary & outer.boundary).length >= 1.8 for k in report["furniture"])
    waits = report["waiting"]
    aspect = max(
        max(a / b, b / a)
        for a, b in [
            (rooms[k].bounds[2] - rooms[k].bounds[0], rooms[k].bounds[3] - rooms[k].bounds[1])
            for k in waits
        ]
    )
    return dict(
        **measures,
        extended=extended(layout, report, journeys, project),
        occupied=round(footprint.area, 3),
        void=round(outer.area - footprint.area, 3),
        perimeter=round(outer.length, 2),
        fill=round(footprint.area / outer.envelope.area, 4),
        cycles=len(nx.cycle_basis(graph)),
        seats=[len(waits[k]["seats"]) for k in sorted(waits)],
        worst_hall_aspect=round(aspect, 2),
        external_clinics=wall,
        equipment_failed=sum(v["status"] != "passed" for v in equipment.values()),
        equipment=len(equipment),
        clinics=len(lengths),
        fit=report["summary"]["consultations_fit"],
    )
