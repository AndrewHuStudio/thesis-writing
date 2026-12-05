"""Project only realizable single-zone designs into the existing checked generation contract."""

from domain.floor_draft import fingerprint
from domain.site_layout import placement
from domain.inputs import DesignError, boundary_from, pair_key, validate_program
from domain.topology_input import constraints, mapped_rooms
from domain.topology_graph import generation_program, zone_graph, zone_revision
from integrations.resources import read_vocabulary


def single_corridor(candidate):
    return [n["id"] for n in candidate["nodes"] if n["kind"].endswith("corridor")] == ["@corridor"]


def generation_handoff(data, candidate, rooms, rules, model_rows, model):
    site, brief = data.get("site", {}), data.get("brief", {})
    if brief.get("status") == "draft":
        return None, "未确认的首层草稿可用于组织探索，正式交接需核对需求。"
    if not single_corridor(candidate):
        return None, "当前几何生成器仅支持单条公共走廊。"
    ring, _ = placement(site)
    if not ring:
        return None, "需提供用地红线、建筑退线或已有固定轮廓。"
    if site.get("entries") or any(r.get("modes") for r in rooms):
        return None, "具名入口或指定通行权限需由支持该条件的几何生成器承接。"
    if any(r["priority"] == "hard" and r["relation"] not in ("direct", "forbid_direct", "via_corridor")
           for r in rules):
        return None, "当前几何生成器不能保证全部指定的硬关系。"
    if any(brief.get(k) for k in ("clean_supply_route", "used_supply_route")) or any(
            row.get("priority") == "pending" for row in rules):
        return None, "物资流线或待确认条件仍需落实。"
    if any(rule.get("origin") == "standard" and rule["priority"] == "hard" for rule in rules):
        return None, "规范条文需保留适用条件并由后续审查核对。"
    clauses = [c for c in data.get("standards", []) if "pair" not in c or "relation" not in c]
    if any(c.get("priority", c.get("strength")) in ("hard", "required") and
           (c.get("verified") is True or c.get("evidence_status") == "page_checked") for c in clauses):
        return None, "已核实的强制条文仍需确认适用条件和可执行检查。"
    ids = {r["id"] for r in rooms}
    selected = [e["pair"] for e in candidate["edges"] if e["kind"] == "access" and set(e["pair"]) <= ids]
    required = [r["pair"] for r in rules if r["relation"] == "direct" and r["priority"] == "hard"]
    forbidden = [r["pair"] for r in rules if r["relation"] in ("via_corridor", "forbid_direct") and r["priority"] == "hard"]
    options = {tuple(p) for p in [*brief.get("optional_connections", []), *selected]}
    geometry_input = {k: site[k] for k in ("entrance_point", "entrance_edge") if k in site}
    geometry_input["boundary"] = ring
    try:
        program = validate_program(dict(brief, rooms=rooms, required_connections=required,
                                        optional_connections=[list(p) for p in sorted(options)],
                                        forbidden_connections=forbidden), read_vocabulary()["types"])
    except (DesignError, OSError) as exc:
        return None, str(exc)
    advice = dict(source="topology_rules", preferred_pairs=[p for p in selected if p not in required],
                  near_entrance=[], rejected=[], note="来自已审阅的拓扑候选。")
    graph = zone_graph(boundary_from(geometry_input), program, advice, model_rows, model)
    review_items = [dict(pair=e["pair"], kind=e["kind"], source=e["source"], status="pending")
                    for e in candidate["edges"] if not e["modes"]]
    review_items.extend(dict(pair=e["pair"], modes=e["modes"], kind="access_permissions", status="pending")
                        for e in candidate["edges"] if e["modes"])
    review_items.extend(dict(kind="standard", status="pending", clause=c) for c in clauses)
    return dict(**geometry_input, program=program, topology=graph, review_items=review_items), None


def confirmed_projection(record, approval, boundary, program, vocabulary):
    if (record.get("design_version") != "plan_topology.v1" or not approval or record.get("checksum") != approval or
            fingerprint({k: v for k, v in record.items() if k != "checksum"}) != approval):
        raise DesignError("请确认当前版本的拓扑候选。")
    transfer = record.get("handoff")
    if record["status"] != "awaiting_review" or not transfer:
        raise DesignError(record.get("handoff_reason") or "当前候选尚不能交付单区生成。")
    data = record["input"]
    rooms = mapped_rooms(data["brief"])
    baseline = validate_program(dict(data["brief"], rooms=rooms), vocabulary["types"])
    ordered = program | {"rooms": sorted(program["rooms"], key=lambda r: r["id"])}
    approved_ring, _ = placement(data["site"])
    if zone_revision(boundary, ordered) != zone_revision(boundary_from(data["site"] | {"boundary": approved_ring}), baseline):
        raise DesignError("边界或需求已更改，请重新进行拓扑设计。")
    candidate = next((c for c in record["alternatives"] if c["id"] == record["selected"] and c["eligible"]), None)
    if not candidate or candidate["edges"] != record["edges"] or candidate["nodes"] != record["nodes"]:
        raise DesignError("所选图谱与候选记录不一致。")
    regenerated, _ = generation_handoff(data, candidate, rooms, constraints(data), record["candidates"], record["model"])
    if fingerprint(regenerated) != fingerprint(transfer):
        raise DesignError("图谱投影与已核对的空间、关系或尺寸不一致。")
    projected = validate_program(transfer["program"], vocabulary["types"])
    graph = transfer["topology"]
    checked = generation_program(boundary, projected, graph, graph["checksum"])
    required = set(map(tuple, checked["required_connections"]))
    ids = {r["id"] for r in rooms}
    doors = {tuple(e["pair"]) for e in candidate["edges"] if e["kind"] == "access" and "@entry" not in e["pair"]}
    if doors != required | {pair_key("@corridor", rid) for rid in ids}:
        raise DesignError("单区几何生成器不能落实当前图谱的全部门。")
    if (not set(map(tuple, program["required_connections"])) <= required or
            required.intersection(map(tuple, program["forbidden_connections"]))):
        raise DesignError("所选图谱与当前任务书的直连约束冲突。")
    return checked, graph
