"""Indoor public routes through authorized openings, door midpoint to door midpoint."""

from paired import design, b, members
from dimensions import net_spaces, walks
from statistics import mean
from shapely import Point, LineString, get_coordinates, prepare, box, union_all
from itertools import combinations, product
from check import shapes
import networkx as nx

unit = design["metres_per_unit"]
inset = design["wall"] / 2 / unit


def transfer(net, doors):
    """Visibility graph inside one clear floor polygon. No window or control edge."""
    corners = list(dict.fromkeys(map(tuple, get_coordinates(net))))
    g = nx.Graph()
    prepare(net)
    for a, c in combinations(corners, 2):
        edge = LineString([a, c])
        if net.covers(edge):
            g.add_edge(a, c, weight=edge.length * unit)
    landings = {}
    for i, d in doors:
        pos = d["point"].copy()
        axis = d["axis"]
        for sign in (1, -1):
            pos[axis] = d["point"][axis] + sign * (inset + 1e-5)
            if net.covers(Point(pos)):
                break
        else:
            raise AssertionError("blocked landing")
        pos = tuple(pos)
        for c in corners + list(landings.values()):
            if c != pos:
                edge = LineString([c, pos])
                if net.covers(edge):
                    g.add_edge(c, pos, weight=edge.length * unit)
        landings[i] = pos
    for i, pos in landings.items():
        dist = nx.single_source_dijkstra_path_length(g, pos)
        for j, other in landings.items():
            if i < j:
                yield i, j, dist[other] + design["wall"]


def journeys(plan):
    net = net_spaces(plan, design)
    doors = plan["doors"]
    public = [(i, d) for i, d in enumerate(doors) if d["mode"] in ("main", "public", "patient")]
    entry = next(i for i, d in public if d["mode"] == "main")
    graph = nx.Graph()
    branch = {}
    for k in b["rooms"]:
        ports = [(i, d) for i, d in public if k in (d["a"], d["b"])]
        if len(ports) < 2:
            continue
        # Public links open on distribution areas. Patient rooms are terminals.
        gates = [i for i, d in ports if d["mode"] in ("main", "public")]
        if not gates:
            continue
        sub = nx.Graph()
        for i, j, w in transfer(net[k], ports):
            graph.add_edge(i, j, weight=w, via=k)
            sub.add_edge(i, j, weight=w)
        local = nx.multi_source_dijkstra_path_length(sub, gates)
        for i, d in ports:
            if d["mode"] == "patient" and d["a"] == k:
                branch[d["b"]] = local[i]
    lengths, paths = nx.single_source_dijkstra(graph, entry)
    patient = {d["b"]: i for i, d in public if d["mode"] == "patient"}
    clinical = [k for k in patient if b["rooms"][k]["kind"] == "consultation"]
    values = {k: lengths[i] for k, i in patient.items()}
    assert len(clinical) == sum(r["kind"] == "consultation" for r in b["rooms"].values())
    return dict(
        patient_mean=mean(values.values()),
        patient_max=max(values.values()),
        mean=mean(values[k] for k in clinical),
        worst=max(values[k] for k in clinical),
        branch=max(branch[k] for k in clinical),
        local=branch,
        dist=values,
        routes={k: paths[i] for k, i in patient.items()},
    )


def reserve(plan, pairs):
    polys = shapes(plan)
    half = design["post"] / 2 / unit
    blockers = [box(x - half, y - half, x + half, y + half) for x, y in product(*plan["grid"])]
    for d in plan["doors"]:
        j = 1 - d["axis"]
        pts = [d["point"][:], d["point"][:]]
        for i, s in enumerate((-1, 1)):
            pts[i][j] += s * d["width"] / 2
        blockers.append(LineString(pts).buffer(inset, cap_style="square"))
    occupied = union_all(blockers)
    return [
        polys[a].boundary.intersection(polys[z].boundary).difference(occupied).length * unit
        for a, z in pairs
    ]
