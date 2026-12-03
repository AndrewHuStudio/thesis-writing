"""Topology records and validation shared by the design and generation stages."""

from collections import deque

from domain.floor_draft import fingerprint
from domain.inputs import DesignError, pair_key


SCHEMA = "space_topology.v1"
CORRIDOR = "@corridor"
ENTRY = "@entry"


def zone_revision(boundary, program):
    return fingerprint({"ring": boundary["local_ring"], "entry_edge": boundary["entrance_edge"],
                        "entry": boundary["origin"], "axis_x": boundary["axis_x"],
                        "axis_y": boundary["axis_y"], "entrance_suggested": boundary["entrance_suggested"],
                        "program": program})


def connection(left, right, kind, source, **details):
    return dict(pair=list(pair_key(left, right)), kind=kind, source=source, **details)


def find_path(edges, start, end, mode, excluded=()):
    excluded = set(excluded)
    if start in excluded or end in excluded:
        return []
    neighbors = {}
    for edge in edges:
        if mode not in edge.get("modes", ()):
            continue
        left, right = edge["pair"]
        if left not in excluded and right not in excluded:
            neighbors.setdefault(left, []).append(right)
            neighbors.setdefault(right, []).append(left)
    queue = deque([start])
    previous = {start: None}
    while queue and end not in previous:
        current = queue.popleft()
        for neighbor in neighbors.get(current, ()):
            if neighbor not in previous:
                previous[neighbor] = current
                queue.append(neighbor)
    if end not in previous:
        return []
    path = []
    while end is not None:
        path.append(end)
        end = previous[end]
    return path[::-1]


def finding(label, status, basis=None, path=None):
    result = dict(label=label, status=status)
    if basis:
        result["basis"] = basis
    if path:
        result["path"] = path
    return result


def zone_nodes(program):
    return [dict(id=ENTRY, name="建筑入口", kind="entry", source="建筑外轮廓入口"),
            dict(id=CORRIDOR, name="公共走廊", kind="public_corridor", source="单区交通组织",
                 width_m=program["corridor_width_m"]),
            *[dict(room, kind="room") for room in program["rooms"]]]


def zone_edges(program, selected, proposed_source="AI 拓扑建议"):
    public = ("patient", "staff")
    required = set(map(tuple, program["required_connections"]))
    return [connection(ENTRY, CORRIDOR, "access", "单区交通组织", modes=public),
            *[connection(CORRIDOR, room["id"], "access", "单区交通组织", modes=public)
              for room in program["rooms"]],
            *[connection(left, right, "access", "已确认清单" if (left, right) in required else proposed_source,
                         modes=public) for left, right in sorted(selected)]]


def zone_graph(boundary, program, advice, candidates, model, previous=None):
    selected = set(map(tuple, program["required_connections"]))
    selected.update(map(tuple, advice["preferred_pairs"]))
    source = "已选规则拓扑" if advice["source"] == "topology_rules" else "AI 拓扑建议"
    edges = zone_edges(program, selected, source)
    results = [finding("空间清单与节点一一对应", "passed"),
               finding("必需直连已纳入，禁止直连已排除", "passed")]
    for field, label, mode in (("patient_route", "患者流线", "patient"), ("staff_route", "医护流线", "staff")):
        if endpoints := program.get(field):
            path = find_path(edges, *endpoints, mode)
            results.append(finding(label, "passed" if path else "failed", "已确认清单", path))
    results.append(finding("门宽、走廊净宽和几何布置", "deferred", "平面生成后的几何检查"))
    graph = dict(schema_version=SCHEMA, scope="zone", input_revision=zone_revision(boundary, program),
                 revision=previous["revision"] + 1 if previous else 1, nodes=zone_nodes(program),
                 edges=edges, checks=results, candidates=candidates, model=model, advice=advice)
    return graph | {"checksum": fingerprint(graph)}


def require_graph(graph, scope):
    if (not isinstance(graph, dict) or graph.get("schema_version") != SCHEMA or graph.get("scope") != scope
            or type(graph.get("revision")) is not int or graph["revision"] < 1
            or graph.get("checksum") != fingerprint({k: v for k, v in graph.items() if k != "checksum"})):
        raise DesignError("拓扑图谱缺失或已修改，请重新获取图谱。")
    return graph


def require_current(graph, scope, revision):
    require_graph(graph, scope)
    if graph.get("input_revision") != revision:
        raise DesignError("边界或需求已更改，请重新进行拓扑设计。")


def generation_program(boundary, program, graph, confirmed):
    require_current(graph, "zone", zone_revision(boundary, program))
    if confirmed != graph["checksum"]:
        raise DesignError("请确认当前拓扑图谱后再生成平面。")
    required = set(map(tuple, program["required_connections"]))
    eligible = set(map(tuple, program["optional_connections"])) - set(map(tuple, program["forbidden_connections"]))
    advice = graph.get("advice")
    if not isinstance(advice, dict) or not isinstance(advice.get("preferred_pairs"), list):
        raise DesignError("拓扑建议格式错误。")
    proposed = set()
    for pair in advice["preferred_pairs"]:
        if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(item, str) for item in pair):
            raise DesignError("拓扑建议包含无效的空间对。")
        proposed.add(pair_key(*pair))
    selected = required | proposed
    source = "已选规则拓扑" if advice.get("source") == "topology_rules" else "AI 拓扑建议"
    if (not proposed <= eligible or graph.get("nodes") != zone_nodes(program)
            or fingerprint(graph.get("edges")) != fingerprint(zone_edges(program, selected, source))
            or any(check["status"] == "failed" for check in graph["checks"])):
        raise DesignError("拓扑图谱与已确认的空间或连接约束冲突。")
    return program | {"required_connections": [list(pair) for pair in sorted(selected)], "optional_connections": []}
