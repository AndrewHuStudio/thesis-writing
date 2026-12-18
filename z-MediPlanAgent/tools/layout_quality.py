"""Independent delivery gate over the 02A audit, room fits and explicit transit rights."""

from collections import Counter

import networkx as nx
from shapely import LineString

from core.tools import ToolError
from tools.layout_contract import BRIEF_KEY, TOPOLOGY_KEY, INPUT_FIELDS, prepare_layout_input
from tools.layout_design import polygon, project_input
from tools.layout_equipment import equipment
from tools.layout_geometry import audit_layout
from tools.layout_geometry.audit import fingerprint
from tools.layout_geometry.routes import RouteTracer
from tools.layout_interfaces import interfaces
from tools.layout_use import room_witnesses, waiting_test
from tools.layout_units import check_units, unit_input, service_project

METHOD = "metric-schematic-2"
SCHEDULE_ONLY = "按本版房间表逐项核对数量和单间净面积。"


def mapping_digest(source, rules, rooms):
    """Pin the interpretation to all text, target values and checks, not just the source ID."""
    return fingerprint({"source": source, "rules": rules, "rooms": rooms})


def verified_mapping(row, project, rules, rooms):
    src = row["source_record"]
    if rooms and src["description"] == SCHEDULE_ONLY and not rules:
        return True
    digest = mapping_digest(src, rules, rooms)
    return bool(rooms or rules) and any(
        isinstance(review, dict)
        and review.get("sha256") == digest
        and review.get("reference")
        and review.get("kind") in ("project_record", "user_confirmed")
        for review in project.get("reviewed_layout_mappings", [])
    )


def permitted_routes(topology, audit, prohibited):
    instances = topology["instances"]
    nodes = {r["id"]: r["node_id"] for r in instances}
    doors = nx.Graph()
    doors.add_nodes_from(nodes)
    doors.add_edges_from(
        (d["from_id"], d["to_id"])
        for d in audit["openings"]
        if d["status"] == "valid" and d["to_id"] is not None
    )
    origins = set(audit["entrances"]["valid_exterior_entrance_ids"])
    assignments = topology["entrance_assignments"]
    defaults = {r["id"] for r in instances if r["semantics"]["type"] in ("corridor", "hall")}
    missing = []
    defaults -= prohibited
    infrastructure = {
        r["id"] for r in instances if r["room_id"] is None and r["semantics"]["type"] in ("hall", "corridor")
    }
    for target in set(nodes) - origins:
        choices = [(origins, defaults)] if not assignments else []
        for row in audit["entrances"]["assignments"]:
            transfer = target in infrastructure and target in row["transit_ids"] and target not in prohibited
            if transfer or target in row["reached_ids"] or target in row["missing_ids"]:
                choices.append((set(row["entrance_ids"]), set(row["transit_ids"]) - prohibited))
        if not any(
            nx.has_path(doors.subgraph(transit | {start, target}), start, target)
            for starts, transit in choices
            for start in starts
        ):
            missing.append(target)
    for row in audit.get("via", []):
        missing.extend(set(row["route"][1:-1]) & prohibited)
    for row in audit["circulation"]:
        route = row["route"]
        missing.extend(set(route[1:-1]) & prohibited)
        if row["kind"] != "patient":
            continue
        allowed = defaults
        if assignments:
            matches = [
                set(a["transit_ids"])
                for a in audit["entrances"]["assignments"]
                if route[-1] in a["reached_ids"]
                and (route[0] not in origins or route[0] in a["entrance_ids"])
            ]
            if any(set(route[1:-1]) <= ids for ids in matches):
                continue
            allowed = set()
            if not matches:
                missing.append(row["flow_id"])
        missing.extend(set(route[1:-1]) - allowed)
    return sorted(set(missing))


def assess(snapshot, layout, criteria):
    handoff = prepare_layout_input(snapshot, {k: layout[k] for k in INPUT_FIELDS})
    topology = handoff[TOPOLOGY_KEY]
    site = layout["site"]
    project = snapshot.read(["project"])["project"][1] or {}
    project = service_project(project, handoff[BRIEF_KEY])
    schedules = {c["schedule_requirement"] for c in criteria if set(c) == {"schedule_requirement"}}
    report = audit_layout(
        snapshot, layout, criteria=[c for c in criteria if set(c) != {"schedule_requirement"}]
    )
    rooms = {row["id"]: polygon(row) for row in layout["spaces"]}
    types = {row["id"]: row["type"] for row in report["spaces"]}
    blocks = []
    for issue in report["issues"]:
        if issue["severity"] == "error":
            blocks.append([issue["code"], issue["object_ids"]])
    if any(
        r["origin"]["kind"] == "test_assumption"
        for r in [
            site["boundary"],
            *site["buildable_areas"],
            *site["entrance_anchors"],
            *project.get("fixed_objects", []),
            *project.get("layout_site", {}).get("buildable_areas", []),
        ]
    ):
        blocks.append(["assumed_site", []])
    for door in report["openings"]:
        points = (door.get("approach") or {}).get("points_m", [])
        if len(points) < 2:
            continue
        for fixed in project.get("fixed_objects", []):
            if LineString(points).intersects(polygon(fixed)):
                blocks.append(["blocked_approach", [door["id"], fixed["id"]]])
    brief = handoff[BRIEF_KEY]
    for room in brief["rooms"]:
        for field in ("count", "unit_net_m2"):
            if room[field]["status"] in ("pending", "assumption"):
                blocks.append(["unconfirmed_schedule", [room["id"], field]])
    for key, actual in [
        ("site_m2", report["site"]["site_area_m2"]),
        ("buildable_footprint_m2", report["site"]["occupied_union_m2"]),
    ]:
        target = brief["site"][key]
        if target["status"] in ("project_record", "user_confirmed") and (
            actual is None
            or (abs(actual - target["value"]) if key == "site_m2" else actual - target["value"]) > 1e-6
        ):
            blocks.append(["site_mismatch", [key, actual, target["value"]]])
    if brief["site"]["target_gross_floor_m2"]["status"] in ("project_record", "user_confirmed"):
        blocks.append(["gross_floor_area_unverified", []])
    for row in report["spaces"]:
        if row["room_id"] and (
            row["status"] != "measured"
            or row["brief_area_target"]["value"] is None
            or abs(row["area_deviation_m2"]) > 0.005
        ):
            blocks.append(["net_area", [row["id"], row.get("area_m2"), row["brief_area_target"]["value"]]])
        if row.get("enclosing_short_m", 0) < 1.75 - 1e-6:
            blocks.append(["short_span", [row["id"]]])
    inventory = Counter(r["room_id"] for r in report["spaces"] if r["room_id"])
    targets = {r["id"]: r["count"]["value"] for r in brief["rooms"]}
    if inventory != targets:
        blocks.append(["inventory", sorted(set(inventory) ^ set(targets))])
    if schedules - {r["id"] for r in brief["requirements"]}:
        raise ToolError("unknown_schedule", "Use the ID of an existing full room schedule requirement")
    for row in report["professional_text"]:
        src = row["source_record"]
        schedule = row["kind"] == "brief_requirement" and src["id"] in schedules
        if schedule:
            if (
                src["kind"] != "other"
                or set(src["entity_ids"]) != set(targets)
                or any(
                    r[field]["status"] not in ("user_confirmed", "project_record")
                    for r in brief["rooms"]
                    for field in ("count", "unit_net_m2")
                )
            ):
                raise ToolError(
                    "invalid_schedule",
                    "Only complete confirmed room-list restatements can use schedule_requirements",
                )
            row.update(
                status="mapped_room_inventory",
                measured_counts=dict(inventory),
                measured_total_m2=sum(s["area_m2"] for s in report["spaces"] if s["room_id"]),
            )
        rules = [r for r in criteria if r.get("id") in row["mapped_rule_ids"]]
        if src["priority"] in ("hard", "required") and not verified_mapping(
            row, project, rules, brief["rooms"] if schedule else []
        ):
            row["status"] = "text_requires_professional_review"
            blocks.append(["unverified_text", [row["kind"], src["id"]]])
    for item in report["spatial_preferences"]:
        source = item["source"]["record"]
        if source.get("status") in ("user_confirmed", "project_record") and item["status"] != "observed":
            blocks.append(["unverified_relationship", [source["from_id"], source["to_id"]]])
    extra, prohibited = interfaces(project, rooms, report)
    for row in extra:
        if row["status"] != "passed":
            blocks.append(["unverified_interface", [row["id"], row["from_id"], row["to_id"]]])
    if invalid := permitted_routes(topology, report, prohibited):
        blocks.append(["transit", invalid])
    tracer = RouteTracer(rooms, {d["id"]: d for d in report["openings"]})
    clearance = [
        r["route"]
        for r in report["circulation"]
        if tracer.trace(r["route"], minimum_width=1.2)["status"] != "realized"
    ]
    if clearance:
        blocks.append(["no_1.2m_path_witness", clearance])
    _, fits, _ = room_witnesses(layout, types)
    if missing := sorted(k for k, fit in fits.items() if not fit):
        blocks.append(["consultation_furniture", missing])
    waits = {
        r["id"]: waiting_test(
            r["id"], rooms[r["id"]], report,
            multiple_walls=(project.get("joint_program") or {}).get("generator") in ("layout08", "layout09"),
        )
        for r in report["spaces"]
        if r["type"] == "hall" and r["room_id"]
    }
    capacity = sum(len(w["seats"]) for w in waits.values())
    minimum = project.get("minimum_waiting_seats", 0)
    if type(minimum) is not int or minimum < 0:
        raise ToolError("invalid_waiting_capacity", "Specify a nonnegative integer minimum_waiting_seats")
    if "waiting_units" in project or (minimum and len(waits) > 1):
        areas = {r["id"]: r["unit_net_m2"]["value"] for r in brief["rooms"]}
        if problem := unit_input(project, topology["instances"], areas):
            blocks.append(["waiting_unit_input", [problem]])
        else:
            check_units(project, topology, report, waits, rooms, blocks)
    if capacity < minimum:
        blocks.append(["waiting_capacity", [capacity, minimum]])
    patient_endpoints = {
        endpoint
        for flow in report["circulation"]
        if flow["kind"] == "patient"
        for endpoint in (flow["route"][0], flow["route"][-1])
    }
    if uncovered := set(fits) - patient_endpoints:
        blocks.append(["missing_consultation_routes", sorted(uncovered)])
    if not report["circulation"]:
        blocks.append(["missing_flows", []])
    summary = {
        "eligible": not blocks,
        "geometry": report["status"],
        "blocks": blocks,
        "instances": len(rooms),
        "openings": len(report["openings"]),
        "occupied_m2": report["site"]["occupied_union_m2"],
        "seats": capacity,
        "minimum_seats": minimum,
        "consultations_fit": sum(bool(v) for v in fits.values()),
        "consultations": len(fits),
        "routes": len(report["circulation"]),
        "unverified": report["not_evaluated"] + ["other_room_furniture", "full_waiting_capacity"],
    }
    result = {"method": METHOD, "summary": summary, "audit": report, "waiting": waits, "furniture": fits}
    if extra:
        result["interfaces"] = extra
    return result


def equipment_checks(floor, assessment):
    rooms = {row["id"]: polygon(row) for row in floor["spaces"]}
    types = {r["id"]: r["type"] for r in assessment["audit"]["spaces"]}
    return equipment(rooms, types, assessment["audit"]["openings"])


def measure(snapshot, floor):
    layout = {key: v for key, v in floor.items() if key != "delivery"}
    binding = floor.get("delivery", {})
    if binding.get("geometry_sha256") != fingerprint(layout) or binding.get("method") != METHOD:
        raise ToolError("unbound_layout", "Publish a measured layout using the current method")
    source, _, _ = project_input(snapshot, layout | {"project_revision": layout["site"]["project_revision"]})
    if source["site"] != layout["site"]:
        raise ToolError("unbound_layout", "The supplied site does not match the project record")
    result = assess(snapshot, layout, binding["criteria"])
    if (
        fingerprint(result) != binding["assessment_sha256"]
        or not result["summary"]["eligible"]
        or result["summary"] != binding["checks"]
    ):
        raise ToolError("layout_measurement_mismatch", "Recompute and republish the changed design")
    return result
