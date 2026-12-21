"""Shared-wall openings, anchor-to-door paths and structural coordination."""

from math import dist, ceil
import networkx as nx
from shapely import box, Point, LineString, union_all
from .packing import Conflict
from .site import anchors

BACK = {
    "office",
    "staff_support",
    "sterile_supply",
    "storage",
    "waste_handling",
    "building_services",
    "equipment_room",
    "laboratory",
    "pharmacy",
}


def axis(coords, pitch):
    # Shortest-path fit to wall references, with evenly divided spans inside long runs.
    marks = sorted(set(coords))
    graph = nx.DiGraph()
    for i, a in enumerate(marks):
        for b in marks[i + 1 :]:
            length = b - a
            n = ceil((length - 0.001) / (pitch + 0.6))
            if length / n >= 4.2 or (a == marks[0] and b == marks[-1]):
                graph.add_edge(a, b, cost=n * (1 + ((length / n - pitch) / 1.5) ** 2) + (n - 1) * 3, n=n)
    chosen = nx.shortest_path(graph, marks[0], marks[-1], weight="cost")
    ticks = [marks[0]]
    for a, b in zip(chosen, chosen[1:]):
        n = graph[a][b]["n"]
        ticks.extend(round(a + (b - a) * i / n, 4) for i in range(1, n + 1))
    return ticks


def common(a, b):
    """Return fixed axis, coordinate and shared interval."""
    for dim in (0, 1):
        if a[dim] == b[dim + 2] or a[dim + 2] == b[dim]:
            low = max(a[1 - dim], b[1 - dim])
            high = min(a[3 - dim], b[3 - dim])
            if high > low:
                return dim, max(a[dim], b[dim]), low, high
    return None


def point(dim, c, u):
    return [c, u] if dim == 0 else [u, c]


def visibility(footprint, anchor, door):
    # Visibility graph on the shell. No segment may cross a building interior.
    if footprint.contains(Point(anchor)):
        raise Conflict("approach covered by building", anchor)
    graph = nx.Graph()
    nodes = [tuple(anchor), tuple(door), *list(footprint.exterior.coords)[:-1]]
    for i, a in enumerate(nodes):
        for b in nodes[i + 1 :]:
            if not LineString([a, b]).relate_pattern(footprint, "T********"):
                graph.add_edge(a, b, length=dist(a, b))
    try:
        return [list(p) for p in nx.shortest_path(graph, *nodes[:2], weight="length")]
    except (nx.NetworkXNoPath, nx.NodeNotFound) as exc:
        raise Conflict("outdoor route blocked", anchor, door) from exc


def outside(footprint, anchor, door):
    """Clear the actual outer wall and corner columns. Approach each sill along its normal."""
    gap = footprint.distance(Point(anchor))
    if gap < 0.22:
        raise Conflict("approach too close to shell", anchor)
    # .60 m is a centreline allowance, not a certification of wheelchair clearance.
    stand = min(0.60, gap - 0.01)
    inflated = footprint.buffer(stand, join_style="mitre")
    if inflated.contains(Point(anchor)):
        raise Conflict("anchor behind extended corner", anchor)
    candidates = []
    for dx, dy in [(0, 1), (0, -1), (-1, 0), (1, 0)]:
        staging = [door[0] + dx * stand, door[1] + dy * stand]
        if abs(footprint.distance(Point(staging)) - stand) > 1e-6:
            continue
        # Snap to the buffered envelope to avoid a machine-precision incursion.
        from shapely.ops import nearest_points

        staging = list(nearest_points(inflated.boundary, Point(staging))[0].coords[0])
        try:
            route = visibility(inflated, anchor, staging) + [door]
        except Conflict:
            continue
        if LineString(route).relate_pattern(footprint, "T********"):
            continue
        candidates.append((LineString(route).length, route))
    if not candidates:
        raise Conflict("no clear entrance landing", anchor, door)
    return min(candidates)[1]


def exterior_errors(project, plan):
    boxes = plan["boxes"]
    solid = union_all([box(*r) for r in boxes.values()]).buffer(0.16, join_style="mitre")
    posts = union_all([box(x - 0.18, y - 0.18, x + 0.18, y + 0.18) for x, y in plan["columns"]])
    from shapely import Polygon

    region = project["layout_site"]["boundary"]["polygon"]
    parcel = Polygon(region["exterior"], region.get("holes", []))
    issues = []
    for d in plan["doors"]:
        if d["kind"] != "entry":
            continue
        points = d["path"]
        if (
            len(points) < 3
            or not LineString(points).disjoint(posts)
            or not LineString(points[:-1]).disjoint(solid)
            or not parcel.buffer(1e-7).covers(LineString(points))
            or abs(points[-1][1 - d["axis"]] - points[-2][1 - d["axis"]]) > 1e-6
        ):
            issues.append("exterior clearance " + d["b"])
    return issues


def resolve_exterior(project, plan):
    footprint = union_all([box(*r) for r in plan["boxes"].values()])
    for door in plan["doors"]:
        if door["kind"] == "entry":
            door["path"] = outside(footprint, anchors(project)[door["anchor"]], door["point"])
    plan["exterior"] = "wall_and_column_clearance"
    issues = exterior_errors(project, plan)
    if issues:
        raise Conflict("invalid approach", *issues)
    return plan


def detail(project, org, plan, pitch, previous):
    boxes = plan["boxes"]
    kinds = plan["kinds"]
    footprint = union_all([box(*r) for r in boxes.values()])
    if footprint.geom_type != "Polygon":
        raise Conflict("disconnected footprint")
    if plan.get("assembly") and footprint.interiors:
        raise Conflict("enclosed gap")
    plan["pitch"] = pitch
    plan["grid"] = (
        previous["grid"]
        if previous
        else [axis([x for r in boxes.values() for x in r[i::2]], pitch) for i in range(2)]
    )
    plan["columns"] = [
        [x, y] for x in plan["grid"][0] for y in plan["grid"][1] if footprint.covers(Point(x, y))
    ]
    doors = plan["doors"] = []

    def fit(a, b, wall, kind, width=1.1):
        if not wall:
            raise Conflict("lost common wall", a, b)
        dim, c, l, h = wall
        margin = width / 2 + (0.12 if kind == "open" else 0.23)
        if h - l < 2 * margin - 1e-6:
            raise Conflict("insufficient door frontage", a, b)
        mid = (l + h) / 2
        offsets = [0] + [v * i / 10 for i in range(1, ceil((h - l) * 5) + 1) for v in (-1, 1)]
        for delta in offsets:
            u = round(mid + delta, 4)
            if not l + margin - 1e-6 <= u <= h - margin + 1e-6:
                continue
            if any(
                abs(p[dim] - c) < 0.65 and abs(p[1 - dim] - u) < width / 2 + 0.26 for p in plan["columns"]
            ):
                continue
            here = point(dim, c, u)
            if any(dist(d["point"], here) < (d["width"] + width) / 2 + 0.1 for d in doors):
                continue
            door = dict(a=a, b=b, point=here, axis=dim, width=width, kind=kind)
            doors.append(door)
            return door
        raise Conflict("column or opening conflict", a, b)

    def join(a, b, kind="door", width=1.1):
        return fit(a, b, common(boxes[a], boxes[b]), kind, width)

    if plan.get("assembly"):
        from .interfaces import connect

        return connect(project, org, plan, footprint, fit, join)
    for a, b in org["direct"]:
        join(a, b, "direct")
    for k, h in plan["access"].items():
        room = project["rooms"][k]
        if room["kind"] not in BACK:
            if room["kind"] in {"pharmacy_counter", "registration"}:
                join(k, h, "window", 1.5 if room["kind"] == "pharmacy_counter" else 1.2)
            else:
                join(k, h, "public", 1.2 if room["kind"] == "hall" else 1.1)
        if room["kind"] in BACK or room["kind"] in {
            "pharmacy_counter",
            "consultation",
            "examination",
            "treatment",
            "triage",
            "registration",
            "service",
            "vertical_core",
        }:
            possible = [
                (wall[3] - wall[2], n)
                for n, rect in boxes.items()
                if kinds[n] == "staff"
                and (wall := common(rect, boxes[k]))
                and n.startswith(("$rear:", "$last:"))
            ]
            if not possible:
                raise Conflict("no staff face", k)
            join(k, max(possible)[1], "staff")
            if kinds[h] == "staff":
                join(k, h, "staff")
    corridors = [k for k in boxes if kinds[k] != "room"]
    for i, a in enumerate(corridors):
        for b in corridors[i + 1 :]:
            wall = common(boxes[a], boxes[b])
            if not wall:
                continue
            cat = {kinds[a], kinds[b]}
            if cat == {"staff", "public"}:
                if {a, b} == {"$back", "$street"}:
                    join(a, b, "staff", 1.4)
                continue
            if "public" in cat and "cross" in cat and plan["groups"].get(a, plan["groups"].get(b)) is None:
                continue
            size = wall[3] - wall[2]
            if size < 1.5:
                continue
            width = round(min(2.8 if cat == {"public"} else 1.75, size - 0.45), 2)
            for w in [width, 1.4, 1.1]:
                if w > width:
                    continue
                try:
                    fit(a, b, wall, "open", w)
                    break
                except Conflict:
                    continue
    # A failed junction is a grid conflict. Do not proceed with an isolated aisle or service hall.
    circulation = nx.Graph()
    circulation.add_nodes_from(corridors)
    circulation.add_edges_from(
        (d["a"], d["b"]) for d in doors if d["a"] in circulation and d["b"] in circulation
    )
    for label, allowed, start in (
        ("public", {"public", "cross"}, "$vest"),
        ("staff", {"staff", "cross"}, "$back"),
    ):
        graph = circulation.subgraph([k for k in corridors if kinds[k] in allowed])
        missing = sorted(set(graph) - nx.node_connected_component(graph, start))
        if missing:
            raise Conflict("column or opening conflict", label, *missing)
    gate = gate_factory(project, plan, footprint, fit)
    historical_gates(project, org, plan, gate, corridors)


def gate_factory(project, plan, footprint, fit):
    boxes = plan["boxes"]
    ends = anchors(project)
    plan["entries"] = {}

    def gate(role, key, spaces, width, origin=None):
        anchor = ends[key]
        choices = []
        for a in spaces:
            for dim in (0, 1):
                rect = boxes[a]
                for val in rect[dim::2]:
                    lo, hi = rect[1 - dim :: 2]
                    side = LineString([point(dim, val, lo), point(dim, val, hi)])
                    for seg in getattr(
                        side.intersection(footprint.boundary),
                        "geoms",
                        [side.intersection(footprint.boundary)],
                    ):
                        if seg.length < width + 0.46:
                            continue
                        l, h = sorted(p[1 - dim] for p in (seg.coords[0], seg.coords[-1]))
                        mid = point(dim, val, (l + h) / 2)
                        cost = dist(mid, anchor)
                        if origin:
                            # Account for the distance to a disposal room as well as the receiving point.
                            cost += 3 * dist(mid, origin)
                        choices.append((cost, a, (dim, val, l, h)))
        for _, a, wall in sorted(choices):
            try:
                d = fit(a, "@" + role, wall, "entry", width)
            except Conflict:
                continue
            d.update(anchor=key, path=visibility(footprint, anchor, d["point"]))
            plan["entries"][role] = dict(anchor=key, space=a)
            return
        raise Conflict("no exterior interface", key, role)

    return gate


def historical_gates(project, org, plan, gate, corridors):
    kinds = plan["kinds"]
    doors = plan["doors"]
    gate("main", org["main"], ["$vest"], 2.4)
    for group, key in plan["frame"]["entries"].items():
        gate("split:" + group, key, ["$end:" + group], 1.6)
    service = [k for k in corridors if kinds[k] == "staff"]
    gate("staff", org["staff"], service, 1.4)
    # Prefer an outside door on the generating gallery. A shared landing still counts as a conflict.
    outlets = [k for k in service if k != plan["entries"]["staff"]["space"]] or service
    trips = [t for t in project["trips"] if t["role"] == "waste"]
    plan["disposal"] = {}
    for i, t in enumerate(trips or [None]):
        key = "waste" if i == 0 else f"waste:{i + 1}"
        source = next((k for k in t["stops"] if k != "@"), None) if t else None
        door = next((d for d in doors if d["a"] == source and d["kind"] == "staff"), None)
        affected = [door["b"]] if door and door["b"] in outlets else []
        try:
            gate(key, org["waste"], affected, 1.3, door["point"] if door else None)
        except Conflict:
            if i:
                key = "waste"
            else:
                gate(key, org["waste"], outlets, 1.3, door["point"] if door else None)
        if t:
            plan["disposal"][t["id"]] = key
