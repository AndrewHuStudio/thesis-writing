"""Single clinical binding for submitted and researcher-authored traffic graphs."""

from copy import deepcopy

import networkx as nx

from core.tools import ToolError
from layout_engine.site import anchors, approach_face
from layout_engine.traffic import validate_graph
from .traffic_intent import bind_brief, preflight


def planar_contacts(graph):
    """Every connected region of a single storey contracts to a planar vertex.

    An actual exterior approach also contacts the same unbounded exterior.
    Corner-only incidences, preferences, service and reachability are not edges.
    """
    net = nx.Graph()
    for e in graph["relations"]:
        if e["level"] == "must" and e["type"] in {
            "door",
            "window",
            "open",
            "interface",
        }:
            net.add_edge(e["a"], "@outside" if e["type"] == "interface" else e["b"])
    if not nx.check_planarity(net)[0]:
        _, witness = nx.check_planarity(net, counterexample=True)
        raise ToolError(
            "nonplanar_contacts",
            "单层必须开口不能同时实现 " + str(sorted(witness.edges())),
            affected_entities=tuple(sorted(witness.nodes())),
            retry_unchanged=False,
        )


def checked_graph(brief, graph, sizes):
    p = brief["problem"]
    g = deepcopy(graph)
    validate_graph(g)
    if set(g["nodes"]) != set(sizes) or any(
        sizes.get(k) != v for k, v in p["rooms"].items()
    ):
        raise ToolError("programme", "冻结房间或尺寸不一致")
    gates = [e for e in g["relations"] if e["type"] == "interface"]
    if sorted(e["b"][1:] for e in gates) != sorted(anchors(p)):
        raise ToolError("gate", "每个入口必须恰好一个接口")
    for e in gates:
        k = e["b"][1:]
        face = "WSEN"[approach_face(p, k)]
        if e["level"] != "must" or e.get("face", face) != face:
            raise ToolError("gate", k)
        if k == "main" and (
            g["nodes"][e["a"]]["group"] != "public"
            or sizes[e["a"]]["area"] < p["brief"]["lobby"]
        ):
            raise ToolError("hall", "入口大厅面积不足或分组有误")
    before = len(g["relations"])
    bind_brief(g, brief)
    if len(g["relations"]) != before:
        # Also attach provenance to obligations materialised by the first pass.
        bind_brief(g, brief)
    for edge in g["relations"]:
        if "requirements" in edge:
            unique = []
            for item in edge["requirements"]:
                if item not in unique:
                    unique.append(item)
            edge["requirements"] = unique
    preflight(p, g)
    planar_contacts(g)
    return g
