"""Verify the declared graph and exact court boundaries independently of the solver."""

from itertools import pairwise
import networkx as nx
from shapely import Polygon, box, union_all, Point
from .boundaries import cavities, EXTERIOR
from .structure import network


def check(o, plan, area):
    errors = []
    holes = list(cavities(area))
    gardens = plan.get("courts", [])
    labels = [n for link in o["joins"] for n in link["garden"]]
    if labels != [g["name"] for g in gardens] or len(holes) != len(labels):
        errors.append("court schedule mismatch")
    for g in gardens:
        shape = Polygon(g["outline"])
        if not shape.is_valid or not any(shape.equals(t) for t in holes):
            errors.append("court boundary mismatch")
        else:
            holes.remove(next(t for t in holes if shape.equals(t)))
    if holes:
        errors.append("unassigned enclosed void")
    if len(list(cavities(area.buffer(EXTERIOR, join_style="mitre")))) != len(labels):
        errors.append("wall cavity")
    graph = network(plan)
    if not nx.is_connected(graph) or len(nx.cycle_basis(graph)) != sum(
        len(l["nodes"]) - 1 for l in o["joins"]
    ):
        errors.append("wrong circulation graph")
    if any(not graph.has_edge(a, b) for a, b in plan["links"]):
        errors.append("lost open link")
    for i, row in enumerate(o["sections"]):
        for j, g in enumerate(row["parts"]):
            if isinstance(g, str):
                k = "$hall" if g == "@main" else f"$node{i}_{j}"
                if plan["nodes"].get(k) != g or k not in graph:
                    errors.append("missing node " + g)
            elif any(
                plan.get("returns", {}).get(plan["access"].get(k), plan["access"].get(k)) != f"$run{i}_{j}"
                for k, s in plan["groups"].items()
                if s in g
            ):
                errors.append("wrong clinical range")
    return errors


def exposure(plan):
    cells = {k: box(*r) for k, r in plan["boxes"].items()}
    shape = union_all(list(cells.values()))
    rooms = [cells[k] for k in plan["access"]]
    distances = [r.centroid.distance(shape.boundary) for r in rooms]
    return dict(
        facade_rooms=sum(r.boundary.intersection(shape.boundary).length >= 1 for r in rooms),
        deep=sum(d > 12 for d in distances),
        max_depth=round(max(distances), 1),
        cycles=len(nx.cycle_basis(network(plan))),
        gardens=[round(t.area, 1) for t in cavities(shape)],
        corridor_posts=sum(
            any(plan["kinds"][k] == "corridor" and cell.contains(Point(pt)) for k, cell in cells.items())
            for pt in plan["columns"]
        ),
    )
