"""Translate a versioned draft graph to a checked, reversible Rhino concept preview."""

from itertools import pairwise

from shapely.geometry import LineString, Point

from domain.access_candidates import model_inventory
from domain.floor_topology import candidate_routes
from domain.floor_draft import ENTRY_TOLERANCE_M, fingerprint, release_hash, site_areas, valid_ring
from domain.inputs import DesignError, boundary_from, pair_key, validate_program
from domain.topology_input import mapped_rooms
from orchestration.workflow import execute, result_from
from tools.topology_handoff import single_corridor
from tools.topology_sources import adapt_request


MAX_CONCEPT_ROOMS = 40


def draft_geometry(floor):
    """Use the same adopted boundaries and marked entrances as exploration."""
    site = adapt_request({"floor_draft": floor})["input"]["site"]
    land, setback = site.get("redline"), site.get("setback")
    if not setback:
        raise DesignError("概念几何落位需要有效的建筑退线。")
    site_areas(land, setback)
    ring = site.get("boundary") or setback
    if not valid_ring(setback).covers(valid_ring(ring)):
        raise DesignError("建筑落位边界超出已采用的退线。")
    entries = site.get("entries", [])
    if len(entries) > 1:
        raise DesignError("当前共享走廊生成器无法同时落实多个已标记入口。")
    if not entries:
        if site.get("entry_policy") == "none":
            raise DesignError("当前方案明确不设入口，无法使用需要入口的生成器。")
        return site, boundary_from({"boundary": ring})
    point = Point(entries[0]["point_m"])
    edges = [LineString(edge) for edge in pairwise(ring)]
    index = min(range(len(edges)), key=lambda i: edges[i].distance(point))
    segment = edges[index]
    if segment.distance(point) > ENTRY_TOLERANCE_M:
        raise DesignError("已标记入口与本轮落位边界不重合，请核对入口位置。")
    position = segment.interpolate(segment.project(point))
    return site, boundary_from(dict(boundary=ring, entrance_edge=index, entrance_point=list(position.coords[0])))


def current_graph(floor, graph):
    return bool(floor and graph and graph.get("status") in {"awaiting_review", "initial_assumption"}
                and graph.get("floor_draft_revision") == release_hash(floor)
                and graph.get("checksum") == fingerprint({k: v for k, v in graph.items() if k != "checksum"}))


def concept_options(floor, graph, vocabulary):
    """Use exactly the same preflight for the Lead and the generation tool."""
    if not current_graph(floor, graph):
        return []
    result = []
    for candidate in graph.get("alternatives", []):
        try:
            project_concept(floor, graph, vocabulary, candidate)
            reason = None
        except DesignError as exc:
            reason = str(exc)
        row = dict(candidate_id=candidate["id"], supported=reason is None, reason=reason)
        if reason:
            row["finding"] = dict(code="concept_projection", owner="topology", blocking=True, basis=reason,
                                  candidate_id=candidate["id"], topology_version=graph["checksum"],
                                  spaces=[n["id"] for n in candidate["nodes"] if n["kind"] == "room"])
        result.append(row)
    return result


def concept_basis(floor, graph, candidate_id):
    return dict(action="generate_concept", version=graph["checksum"], candidate_id=candidate_id,
                floor_revision=release_hash(floor))


def project_concept(floor, graph, vocabulary, candidate):
    if not candidate.get("eligible"):
        raise DesignError("该候选未通过拓扑约束检查。")
    if not single_corridor(candidate):
        raise DesignError("该候选需要多条交通路径，当前几何工具仅支持一条共用走廊。")
    if (entry_basis := floor["project"].get("entry_requirement_basis")) and entry_basis == fingerprint(floor["site"].get("entries", [])):
        raise DesignError("建筑师已更正入口要求，请先在当前边界核对并标记新入口。")
    site, boundary = draft_geometry(floor)
    data = graph["input"]
    for role in ("redline", "setback", "boundary", "entries"):
        if data.get("site", {}).get(role) != site.get(role):
            raise DesignError("场地或已标记入口有变动，请用最新资料重建拓扑。")
    room_rows = mapped_rooms(data["brief"])
    if any(row.get("modes") for row in room_rows):
        raise DesignError("图谱指定了房间通行权限，共用走廊工具无法核验门禁分流。")
    if not all(row.get("target_net_m2") or row.get("min_area_m2") for row in room_rows):
        raise DesignError("部分空间没有面积依据，需先补全草稿以供概念出图。")
    if {r["id"] for r in room_rows} != {r["id"] for r in candidate["nodes"] if r["kind"] == "room"}:
        raise DesignError("图谱候选未覆盖当前首层空间实例。")
    types = {row["id"]: row["type"] for row in model_inventory(room_rows, vocabulary)[0]}
    rooms = []
    for room in room_rows:
        target = room.get("target_net_m2")
        bounds = {key: room.get(key) for key in ("min_area_m2", "max_area_m2")}
        if target:
            bounds["min_area_m2"] = bounds["min_area_m2"] or target
            bounds["max_area_m2"] = bounds["max_area_m2"] or round(target * 1.15, 2)
        rooms.append(dict(room, **bounds) | {"type": types.get(room["id"], "unknown")})
    ids = {row["id"] for row in rooms}
    rules = [row for row in graph["constraints"] if row["priority"] == "hard"]
    if any(row["relation"] not in {"direct", "forbid_direct", "via_corridor"} or not set(row["pair"]) <= ids for row in rules):
        raise DesignError("当前生成器无法落实图谱中的必需关系，请调整可执行的布局方案。")
    if any(row.get("strength") == "required" for relation in data["brief"].get("relations", [])
           for row in relation.get("items", [])):
        raise DesignError("任务书含需要专项落实的必需接口，当前概念几何生成器无法校验这些接口。")
    standard_choices = (graph.get("requirements_review") or {}).get("choices") or {}
    if any(row.get("priority", row.get("strength")) in {"required", "hard"} and
           (row.get("verified") or row.get("evidence_status") == "page_checked") and row.get("applies_to") and
           (row.get("review_status") == "architect_confirmed" or standard_choices.get(row.get("id")) == "adopt") and
           not {"pair", "relation"} <= row.keys() for row in data.get("standards", [])):
        raise DesignError("存在已核实且适用的强制条文，当前生成器不能验证该条文。")
    required = [row["pair"] for row in rules if row["relation"] == "direct"]
    forbidden = [row["pair"] for row in rules if row["relation"] != "direct"]
    optional = [edge["pair"] for edge in candidate["edges"] if edge["kind"] == "access" and
                set(edge["pair"]) <= ids and edge["pair"] not in forbidden]
    program = validate_program(dict(rooms=rooms, required_connections=required, optional_connections=optional,
                                    forbidden_connections=forbidden, corridor_width_m=2.4, door_width_m=1.2),
                               vocabulary["types"], max_rooms=MAX_CONCEPT_ROOMS)
    if sum(room["min_area_m2"] or 0 for room in program["rooms"]) >= boundary["summary"]["area_m2"]:
        raise DesignError("房间面积已占满可建范围，无法留出必要的交通余量。")
    routes = candidate_routes(data["brief"].get("route_tasks", []), candidate)
    for field, modes in (("patient_route", "patient"), ("staff_route", "staff")):
        entry_ids = {row["id"] for row in site.get("entries", [])} or {"@entry"}
        paths = [route for route in routes if route.get("mode") == modes]
        for path in paths:
            route_ids = [ref for ref in path.get("path", []) if ref in ids or ref in entry_ids]
            if len(route_ids) >= 2 and route_ids[0] != route_ids[-1]:
                program[field] = ["@entry" if ref in entry_ids else ref for ref in (route_ids[0], route_ids[-1])]
                break
    program["assumptions"] = ["概念试排使用 2.4 m 共用走廊和 1.2 m 门宽校验，正式适用指标待核验。",
                              "按空间净面积目标试排，形体搜索允许向上 15% 的概念余量。"]
    if not site.get("entries"):
        program["assumptions"].append("未提供有效的固定入口，试排使用临时入口。")
    boundary["placement"] = dict(role="setback", setback_verified=True,
                                 **site_areas(site.get("redline"), site["setback"]),
                                 redline=site.get("redline"), setback=site["setback"])
    scores = [row for row in graph.get("candidates", []) if set(row["pair"]) <= ids]
    entry = next((node["id"] for node in candidate["nodes"] if node["kind"] == "entry"), "@entry")
    near = {rid for rid in ids if pair_key(rid, entry) in {tuple(e["pair"]) for e in candidate["edges"]}}
    topology = dict(schema_version=graph["schema_version"], revision=graph["revision"], checksum=graph["checksum"],
                    candidates=scores, model=graph["model"],
                    advice=dict(source="concept_topology", preferred_pairs=optional, near_entrance=sorted(near)))
    return dict(boundary=boundary, program=program, topology=topology), routes


def generate_concept(source, vocabulary, emit):
    floor, graph = source.get("floor"), source.get("topology")
    proof = source.get("concept_authorization")
    if not current_graph(floor, graph) or not isinstance(proof, dict):
        raise DesignError("概念出图使用的首层草稿或图谱已过期。")
    # An old authorization binds only the graph's own selected candidate.
    legacy = proof == {"action": "generate_concept", "version": graph["checksum"]}
    candidate_id = graph["selected"] if legacy else proof.get("candidate_id")
    basis = concept_basis(floor, graph, candidate_id)
    if not legacy and proof != basis:
        raise DesignError("概念出图授权与当前草稿、候选或图谱版本不符。")
    candidate = next((row for row in graph["alternatives"] if row["id"] == candidate_id), None)
    if candidate is None:
        raise DesignError("已指定的拓扑候选不存在。")
    prepared, routes = project_concept(floor, graph, vocabulary, candidate)
    report = result_from(execute(prepared, vocabulary, None, confirmed=True, emit=emit))
    report["topology"]["selected_design"] = dict(selected=candidate["id"], revision=graph["revision"],
                                                 checksum=graph["checksum"], floor_revision=basis["floor_revision"])
    report["design_scope"] = "concept"
    layout = report.get("layout") or {}
    assumptions = prepared["program"]["assumptions"]
    report["verification"] = dict(geometry=report["status"] == "completed", standards="pending",
                                  entry=dict(source="provisional" if prepared["boundary"]["entrance_suggested"] else "marked",
                                             point_m=layout.get("entry")), assumptions=assumptions,
                                  pending=floor.get("pending", []), candidate_id=candidate_id, routes=routes,
                                  relations=relation_receipt(graph, candidate, report),
                                  room_ids=[r["id"] for r in prepared["program"]["rooms"]])
    return report


def relation_receipt(graph, candidate, report):
    """Report only relationships the returned geometry actually establishes."""
    layout = report.get("layout") or {}
    observed = {pair_key(*door["pair"]) for door in layout.get("doors", [])}
    entry_ids = {node["id"] for node in candidate["nodes"] if node["kind"] == "entry"}
    rules = [(r["pair"], r["relation"], r["priority"], r["source"]) for r in graph["constraints"]]
    rules.extend((edge["pair"], edge["kind"], "candidate", edge["source"]) for edge in candidate["edges"])
    rows = []
    for pair, relation, priority, source in rules:
        present = pair_key(*pair) in observed
        state, reason = "unverified", "当前几何检查未验证此类空间关系。"
        if not layout:
            reason = "尚无通过质检的平面。"
        elif relation in {"access", "direct", "forbid_direct", "via_corridor"}:
            if set(pair) & entry_ids and "@corridor" in pair:
                present = bool(layout.get("entry"))
            if relation == "via_corridor":
                passed = not present and all(pair_key(room, "@corridor") in observed for room in pair)
            else:
                passed = not present if relation == "forbid_direct" else present
            state = "realized" if passed else "unrealized"
            reason = "已核对实际开口与公共走廊。" if passed else "实际开口未落实此项关系。"
        rows.append(dict(pair=pair, relation=relation, priority=priority, source=source, status=state, reason=reason))
    return rows


def revise_concept_candidate(floor, graph, repair):
    from integrations.resources import read_vocabulary

    if not isinstance(repair, dict) or not current_graph(floor, graph) or repair.get("base_checksum") != graph["checksum"]:
        raise DesignError("返修所依据的草稿或图谱已过期。")
    options = {row["candidate_id"]: row for row in concept_options(floor, graph, read_vocabulary())}
    current = options.get(graph["selected"]) or {}
    target = options.get(repair.get("candidate_id")) or {}
    if current.get("supported") is not False or not target.get("supported"):
        raise DesignError("返修需要一个未通过落位检查的首选和一个通过检查的替代候选。")
    candidate = next(c for c in graph["alternatives"] if c["id"] == target["candidate_id"])
    revised = {k: v for k, v in graph.items() if k != "checksum"}
    routes = candidate_routes(graph["input"]["brief"].get("route_tasks", []), candidate)
    revised.update(selected=candidate["id"], nodes=candidate["nodes"], edges=candidate["edges"],
                   checks=candidate["checks"], routes=routes, revision=graph["revision"] + 1,
                   parent_checksum=graph["checksum"], handoff=None,
                   repair=dict(issue=current["finding"], selected=candidate["id"], reason=repair.get("reason"),
                               recheck="projection_passed", owner="topology"))
    if review := revised.get("requirements_review"):
        revised["requirements_review"] = dict(review, routes=routes)
    return revised | {"checksum": fingerprint(revised)}
