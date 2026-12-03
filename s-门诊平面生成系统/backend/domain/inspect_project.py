"""Select verified project details for a coordinator query without duplicating the entire artifact."""

from domain.inputs import DesignError
from domain.project_context import inventory


SECTIONS = {"spaces", "departments", "route_tasks", "relations", "findings", "topology", "plan",
            "area_account", "standards", "cases", "design_notes", "research", "entries", "pending", "blockers"}


def inspect_query(value):
    if not isinstance(value, dict) or set(value) - {"section", "ids", "offset"} or value.get("section") not in SECTIONS:
        raise DesignError("请选择可查阅的成果类别。")
    ids = value.get("ids", [])
    offset = value.get("offset", 0)
    if not isinstance(ids, list) or len(ids) > 30 or any(not isinstance(s, str) or len(s) > 120 for s in ids):
        raise DesignError("查阅编号或名称格式无效。")
    if type(offset) is not int or offset < 0:
        raise DesignError("查阅起始位置无效。")
    return dict(section=value["section"], ids=ids, offset=offset)


def inspect_project(state):
    facts = inventory(state)
    query = state.get("assignment") or {}
    if query:
        section, ids, offset = query["section"], set(query["ids"]), query["offset"]
        value = facts.get(section)
        if isinstance(value, list):
            rows = [r for r in value if not ids or isinstance(r, dict) and
                    (ids.intersection(str(r.get(k)) for k in ("id", "name", "source", "title", "department"))
                     or ids.intersection(r.get("pair", [])))]
            return {section: rows[offset:offset+24], "total_matches": len(rows), "offset": offset}
        if section == "topology" and value:
            edges = [r for r in value["edges"] if not ids or ids.intersection(r.get("pair") or [])]
            nodes = [r for r in value["nodes"] if not ids or r.get("id") in ids or r.get("space_id") in ids]
            return {section: {**value, "edges": edges[offset:offset+24], "nodes": nodes[offset:offset+24],
                              "edge_count": len(edges), "node_count": len(nodes)}}
        return {section: value}
    graph = facts.get("topology") or {}
    if facts["space_count"] <= 24 and len(graph.get("edges") or []) <= 24:
        return facts
    brief = {k: facts[k] for k in ("space_count", "project", "blockers", "pending") if k in facts}
    brief["available_sections"] = {k: len(v) if isinstance(v, list) else True for k, v in facts.items() if k in SECTIONS and v}
    if graph:
        brief["topology"] = {k: graph[k] for k in ("revision", "scope", "selected", "confirmed", "handoff_reason") if k in graph}
        brief["topology"]["edge_count"] = len(graph["edges"])
    return brief
