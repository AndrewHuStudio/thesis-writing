"""Small, reviewed case index. Access labels are not wall openings or authorization."""

import hashlib
import json
from pathlib import Path

import networkx as nx
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[2] / "p-平面标注与数据处理" / "标注试样"
# Researcher's semantic index of annotated public spines, not target shapes.
SPINES = {
    "02": ("S258", "S259", "S260", "S276"),
    "06": ("S209", "S063", "S064", "S066"),
    "09": ("S151", "S049", "S051", "S235"),
}


def extract(index):
    (folder,) = ROOT.glob(index + "_*")
    raw = (folder / "annotation.json").read_bytes()
    obj = json.loads(raw)
    nodes = {s["id"]: s for s in obj["spaces"]}
    graph = nx.Graph()
    gates = {}
    for e in obj["relations"]:
        if e["type"] == "access":
            graph.add_edge(e["source"], e["target"], id=e["id"])
        if e["type"] == "entrance":
            gates[e["id"]] = e["target"]
    axis = SPINES[index]
    spine = graph.subgraph(axis)
    if set(spine) != set(axis) or not nx.is_connected(spine):
        raise ValueError("case annotation changed " + index)
    parts = {}
    for k in axis:
        n = nodes[k]
        attached = [j for j in graph[k] if j not in axis]
        scopes = {}
        for a in attached:
            s = nodes[a]
            scopes.setdefault(s["scope"], []).append([a, s["name"], graph[k][a]["id"]])
        region = Polygon(n["polygon_px"])
        exterior = {
            j: round(region.distance(Polygon(v["polygon_px"])), 2)
            for j, v in nodes.items()
            if v["type"] in ("landscape", "courtyard")
        }
        parts[k] = dict(
            name=n["name"],
            level=n["level"],
            area_ratio=n["area_ratio"],
            scope=n["scope"],
            groups=scopes,
            landscape_px=exterior,
        )

    def closest(ids):
        options = []
        for a in ids:
            if a not in graph or not nx.has_path(graph, axis[0], a):
                continue
            path = nx.shortest_path(graph, a, axis[0])
            options.append((len(path), path))
        return min(options)[1] if options else []

    return dict(
        case=index,
        name=folder.name,
        sha256=hashlib.sha256(raw).hexdigest(),
        parts=parts,
        entrance_targets=gates,
        nearest_entrance=closest(gates.values()),
        nearest_core=closest(k for k, v in nodes.items() if v["type"] == "vertical_core"),
        links=sorted([*sorted((a, b)), e["id"]] for a, b, e in spine.edges(data=True)),
        cycles=len(nx.cycle_basis(spine)),
        branches=spine.degree[axis[0]],
    )


def cards():
    result = []
    for index in SPINES:
        s = extract(index)
        rows = {}
        for k, v in s["parts"].items():
            groups = {key: list(dict.fromkeys(x[1] for x in items))[:3] for key, items in v["groups"].items()}
            closest = min(v["landscape_px"].items(), key=lambda item: item[1], default=None)
            rows[k] = dict(
                name=v["name"],
                level=v["level"],
                scope=v["scope"],
                area_ratio=v["area_ratio"],
                examples=groups,
                nearest_landscape_px=closest,
            )
        result.append(
            dict(
                case=index,
                spaces=rows,
                links=s["links"],
                hall_branches=s["branches"],
                public_cycles=s["cycles"],
                nearest_core=s["nearest_core"],
                entrance_path=s["nearest_entrance"],
                source=s["sha256"],
            )
        )
    return result
