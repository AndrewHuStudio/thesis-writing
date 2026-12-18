"""Compile district permissions into v4 and verify them on the realized portal graph."""

from statistics import median

import networkx as nx
from shapely import Polygon, union_all
from core.artifacts import validate_value
from core.tools import ToolError
from tools.layout_design import polygon
from tools.layout_embedding import formal_graph
from tools.layout_journeys import Walking, service
from tools.layout_quality import assess
from tools.spatial_topology import SPATIAL_TOPOLOGY
from .districts import PUBLIC
from .proposal import generate, quality, revise

BASIS = ["organization"]
DELIVERY = {"waste_handling", "sterile_supply", "storage", "hospital_logistics", "equipment_room"}


def compile_patch(f, brief):
    orig = {r["id"]: r for r in brief["rooms"]}
    roles = {k: a["id"].split(":")[1] for k, a in f.zoning.roles.items()}
    p = roles["patient"]
    graph = nx.Graph(sorted(f.edges))
    if not nx.is_connected(graph) or set(f.names) & orig.keys():
        raise ToolError("unsupported", "Disconnected traffic or node identifier collision")
    groups = {"arrival": "门诊公共区"}
    labels = {key: "arrival" for key in f.names}
    if "returnway" in f.names:
        groups["support"] = "医护及后勤"
        labels["returnway"] = "support"
        labels.update({k: "support" for k in roles.values() if k != p})
    for i, pod in enumerate(f.zoning.pods):
        tag = f"zone{i}"
        groups[tag] = orig[pod.hall.node]["name"] + "服务区"
        labels[f"pod{i}"] = tag
        labels.update({r.node: tag for r in [pod.hall, *pod.members]})
    labels.update({r.node: "arrival" for r in f.zoning.plaza})
    labels.update({r.node: "support" for r in f.zoning.back})
    use = {r.node: r.kind for r in f.zoning.rooms}
    use.update({k: "entrance" if k in roles.values() else "corridor" for k in f.names})
    nodes = []
    for k, t in sorted(use.items()):
        name = orig[k]["name"] if k in orig else f.names[k]
        nodes.append(
            dict(
                id=k,
                name=name,
                group_id=labels[k],
                room_id=k if k in orig else None,
                quantity=orig[k]["count"]["value"] if k in orig else 1,
                semantics=dict(
                    type=t,
                    level="open_space" if t in ("entrance", "corridor", "hall") else "room",
                    known="unknown",
                    scope="outpatient",
                    functional_zone="unknown",
                ),
                basis_ids=BASIS,
            )
        )
    corridors = {k for k, t in use.items() if t in ("corridor", "hall")}
    public = {k for k in orig if use[k] in PUBLIC}
    staff = set(orig) - public
    assignments = []
    flows = []

    def grant(tag, origin, targets, via):
        if not targets:
            return
        assignments.append(
            dict(
                id=tag,
                entrance_node_ids=[origin],
                target_node_ids=sorted(targets),
                transit_node_ids=sorted(via),
                basis_ids=BASIS,
            )
        )
        for target in sorted(targets):
            allowed = graph.subgraph(via | {origin, target})
            if not nx.has_path(allowed, origin, target):
                raise ToolError("inaccessible", "No authorized route for " + tag + " to " + target)
            route = nx.shortest_path(allowed, origin, target)
            kind = {"waste_handling": "soiled_material", "sterile_supply": "clean_supply"}.get(
                use[target], "patient" if tag == "patients" else "staff"
            )
            flows.append(
                dict(
                    id=f"trip{len(flows)}",
                    kind=kind,
                    route=route,
                    description="按入口授权到达，候诊次序另测",
                    basis_ids=BASIS,
                )
            )

    secure = {k for k in f.names if k.startswith("work_") or k in ("returnway", "stafflink")}
    grant("patients", p, public, corridors - secure)
    delivery = {r.node for r in f.zoning.back if r.kind in DELIVERY} if "logistics" in roles else set()
    if "logistics" in roles:
        grant("logistics", roles["logistics"], delivery, {"returnway"})
        if not delivery:
            raise ToolError("missing_input", "Logistics approach needs assigned delivery rooms")
    care = (
        {k for k in public if use[k] in ("consultation", "nurse_station", "treatment")}
        if "staff" in roles
        else set()
    )
    staff_via = corridors
    if "stafflink" in f.names:
        staff_via = corridors - {k for k, t in use.items() if t == "hall"}
    grant("staff", roles.get("staff", p), (staff - delivery) | care, staff_via)
    return dict(
        nodes=nodes,
        summary="候诊服务分区、公共与后勤交通联合试排",
        open_questions=[],
        groups=[dict(id=k, name=v, basis_ids=BASIS) for k, v in groups.items()],
        relations=[
            dict(id=f"edge{i}", kind="access", from_id=a, to_id=b, via_ids=[], basis_ids=BASIS)
            for i, (a, b) in enumerate(sorted(f.edges))
        ],
        circulation=flows,
        constraints=[],
        entrance_assignments=assignments,
        basis=[dict(id="organization", kind="design_judgment", reference=None, statement="分区试排")],
    )


def flow_review(layout, report, journeys, project):
    """Count shared door pairs, rather than calling a compartment name 'flow separation'."""
    rooms = {r["id"]: polygon(r) for r in layout["spaces"]}
    audit = report["audit"]
    walk = Walking(rooms, audit["openings"])
    graph = nx.Graph((d["from_id"], d["to_id"]) for d in audit["openings"] if d["to_id"])
    kind = {r["id"]: r["type"] for r in audit["spaces"]}
    assignments = {a["id"]: a for a in audit["entrances"]["assignments"]}
    public = assignments["patients"]
    no = set(project.get("prohibited_transit", []))

    def pairs(path):
        return {frozenset(p) for p in zip(path, path[1:])}

    used = set()
    through = 0
    must = project["joint_program"].get("mandatory_halls", [])
    for r in journeys["records"]:
        if r["start"] not in public["entrance_ids"]:
            raise ToolError("permissions", "Patient used restricted entry")
        g = graph.subgraph(((set(public["transit_ids"]) - no) | {r["start"], r["clinic"]}) - {r["hall"]})
        if not nx.has_path(g, r["start"], r["clinic"]):
            through += 1
        elif r["hall"] in must:
            raise ToolError("bypass", r["hall"])
        for leg in r["legs"]:
            used.update(pairs(leg["route"]))
    evidence = []
    for role in ("staff", "logistics"):
        if role not in assignments:
            continue
        auth = assignments[role]
        origin = auth["entrance_ids"][0]
        for target in auth["reached_ids"]:
            leg = walk.leg(origin, target, set(auth["transit_ids"]) - no)
            if not leg:
                raise ToolError("inaccessible", target)
            evidence.append(dict(role=role, target=target, kind=kind[target], **leg))
    stats = {}
    for role in ("staff", "logistics"):
        subset = [r for r in evidence if r["role"] == role]
        if not subset:
            continue
        doors = set().union(*(pairs(r["route"]) for r in subset))
        stats[role] = dict(
            count=len(subset),
            median_m=round(median(r["length_m"] for r in subset), 2),
            longest_m=round(max(r["length_m"] for r in subset), 2),
            shared_patient_doors=len(used & doors),
            doors=len(doors),
            via_wait=sum(any(kind[k] == "hall" for k in r["route"][1:-1]) for r in subset),
        )
    mass = union_all(list(rooms.values()))
    holes = [Polygon(h) for h in mass.interiors]
    courts = [h for h in holes if not h.buffer(-2.99).is_empty]
    station = [k for k, t in kind.items() if t == "nurse_station"]
    stats.update(
        nurses_at_hall=sum(any(kind[n] == "hall" for n in graph[k]) for k in station),
        direct_hall=sum(any(kind[n] == "hall" for n in graph[k]) for k in report["furniture"]),
        court_clinics=sum(
            any((rooms[k].boundary & h.boundary).length >= 1.8 for h in courts)
            for k in report["furniture"]
        ),
        through=through,
        courts=len(courts),
        court_m2=round(sum(h.area for h in courts), 3),
        unusable_holes=len(holes) - len(courts),
        approaches={
            r["from_id"]: round(r["approach"]["length_m"], 2) for r in audit["openings"] if not r["to_id"]
        },
    )
    return stats, evidence


def review(record, project, brief, pins):
    state = {
        "project": (pins["project_revision"], project),
        "design_brief": (pins["brief_revision"], brief),
        "spatial_topology": (0, None),
    }

    def read(keys):
        return {k: state[k] for k in keys}

    top = revise(record["patch"], {}, "试排实测", pins["brief_revision"], read)
    validate_value("spatial_topology", SPATIAL_TOPOLOGY, top, read)
    state["spatial_topology"] = (1, top)
    snapshot, _, _, layout, _ = generate(read, pins | {"topology_revision": 1}, record)
    report = assess(snapshot, layout, project.get("layout_criteria", []))
    from tools.layout_units import service_project

    project = service_project(project, brief)
    if not report["summary"]["eligible"]:
        return report["summary"]["blocks"]
    trips = service(layout, report, project)
    if trips["complete"] != trips["requested"]:
        return ["incomplete_service"]
    metrics = quality(layout, report, trips, formal_graph(top), project)
    if metrics["extended"] and metrics["extended"]["complete"] != metrics["clinics"]:
        return ["incomplete_extended"]
    if metrics["equipment_failed"]:
        return ["equipment_failed", metrics["equipment_failed"]]
    detail, _ = flow_review(layout, report, trips, project)
    if detail["unusable_holes"]:
        return ["unusable_holes", detail["unusable_holes"]]
    detail["worst_hall"] = max(trips["records"], key=lambda r: r["length_m"])["hall"]
    detail["internal_max"] = {
        u["hall"]: round(
            max(r["legs"][1]["length_m"] for r in trips["records"] if r["hall"] == u["hall"]), 3
        )
        for u in project["waiting_units"]
    }
    record["metrics"] = dict(**metrics, **detail, instances=len(layout["spaces"]))
    return []
