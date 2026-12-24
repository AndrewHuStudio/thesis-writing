"""Door and hatch placement on an assembled floor."""

from itertools import combinations

import networkx as nx

from .openings import BACK, common, gate_factory
from .packing import Conflict
from .portals import actual
from .relations import permitted
from .site import clinical_group


def connect(project, org, plan, footprint, fit, join):
    boxes = plan["boxes"]
    corridors = [k for k, v in plan["kinds"].items() if v != "room"]
    for a, b in org["direct"]:
        join(a, b, "direct")
    for k, h in plan["access"].items():
        kind = project["rooms"][k]["kind"]
        if kind in ("registration", "pharmacy_counter"):
            dim, c, l, r = common(boxes[k], boxes[h])
            for offset in (0.5, 0.55, 0.45, 0.6, 0.4):
                cut = l + (r - l) * offset
                before = len(plan["doors"])
                try:
                    fit(k, h, (dim, c, l, cut), "window", 1.1)
                    fit(k, h, (dim, c, cut, r), "staff", 1.0)
                    break
                except Conflict:
                    del plan["doors"][before:]
            else:
                raise Conflict("counter needs more frontage", k)
        else:
            join(k, h, "staff" if kind in BACK else "public")
        if k in org.get("work_doors", {}):
            join(k, actual(org["work_doors"][k]), "staff")
        elif k in org["secondary"]:
            for n in sorted(corridors, key=lambda k: not k.startswith("$bay:")):
                if n == h or not common(boxes[k], boxes[n]):
                    continue
                try:
                    join(k, n, "staff")
                    break
                except Conflict:
                    continue
            else:
                raise Conflict("no secondary face", k)

    graph = nx.Graph()
    graph.add_nodes_from(corridors)
    for a, b in combinations(corridors, 2):
        if not permitted(org, a, b):
            continue
        wall = common(boxes[a], boxes[b])
        if wall:
            for width in (2.4, 1.8, 1.35, 1.1):
                try:
                    join(a, b, "open", width)
                    graph.add_edge(a, b)
                    break
                except Conflict:
                    continue
    if not nx.is_connected(graph):
        raise Conflict(
            "unconnected interfaces", *sorted(set(graph) - nx.node_connected_component(graph, "$hall"))
        )
    if plan.get("skeleton"):
        from .portals import arrivals

        return arrivals(project, org, plan, footprint, fit, graph)
    gate = gate_factory(project, plan, footprint, fit)
    gate("main", org["main"], ["$hall"], 2.2)
    for service, key in org["entries"].items():
        if key == org["main"]:
            continue
        g = clinical_group(project, plan["parts"], service)
        gate("split:" + g, key, [k for k in corridors if plan["kinds"][k] != "staff"], 1.5)
    gate("staff", org["staff"], corridors, 1.3)
    gate("waste", org["waste"], corridors, 1.3)
