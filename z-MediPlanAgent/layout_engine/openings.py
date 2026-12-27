"""Shared-wall openings, anchor-to-door paths and structural coordination."""

from math import dist, ceil
import networkx as nx
from shapely import Point, LineString, union_all
from .metric_precision import coordinate, box
from .packing import Conflict
from .site import anchors, approach_face, redline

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


def axis(coords, pitch, avoid=()):
    # Shortest-path fit to wall references, with evenly divided spans inside long runs.
    marks = sorted(set(coords))
    graph = nx.DiGraph()
    for i, a in enumerate(marks):
        for b in marks[i + 1 :]:
            length = b - a
            n = ceil((length - 0.001) / (pitch + 0.6))
            if length / n >= 4.2 or (a == marks[0] and b == marks[-1]):
                cost = n * (1 + ((length / n - pitch) / 1.5) ** 2) + (n - 1) * 3
                if avoid:
                    cost += sum(
                        32
                        for j in range(1, n + 1)
                        for lo, hi in avoid
                        if lo + 0.18 < a + j * length / n < hi - 0.18
                    )
                graph.add_edge(a, b, cost=cost, n=n)
    chosen = nx.shortest_path(graph, marks[0], marks[-1], weight="cost")
    ticks = [marks[0]]
    for a, b in zip(chosen, chosen[1:]):
        n = graph[a][b]["n"]
        ticks.extend(round(a + (b - a) * i / n, 4) for i in range(1, n + 1))
    return ticks


def common(a, b):
    """Return fixed axis, coordinate and shared interval."""
    a, b = tuple(map(coordinate, a)), tuple(map(coordinate, b))
    for dim in (0, 1):
        if a[dim] == b[dim + 2] or a[dim + 2] == b[dim]:
            low = max(a[1 - dim], b[1 - dim])
            high = min(a[3 - dim], b[3 - dim])
            if high > low:
                return dim, max(a[dim], b[dim]), low, high
    return None


def point(dim, c, u):
    return [c, u] if dim == 0 else [u, c]


def visibility(footprint, anchor, door, parcel=None):
    # Visibility graph on the shell. No segment may cross a building interior.
    if footprint.contains(Point(anchor)):
        raise Conflict("approach covered by building", anchor)

    def clear(a, b):
        line = LineString([a, b])
        return not line.relate_pattern(footprint, "T********") and (parcel is None or parcel.covers(line))

    if clear(anchor, door):
        return [list(anchor), list(door)]
    graph = nx.Graph()
    nodes = [tuple(anchor), tuple(door), *list(footprint.exterior.coords)[:-1]]
    if parcel is not None:
        for ring in (parcel.exterior, *parcel.interiors):
            nodes.extend(list(ring.coords)[:-1])
    for i, a in enumerate(nodes):
        for b in nodes[i + 1 :]:
            if clear(a, b):
                graph.add_edge(a, b, length=dist(a, b))
    try:
        return [list(p) for p in nx.shortest_path(graph, *nodes[:2], weight="length")]
    except (nx.NetworkXNoPath, nx.NodeNotFound) as exc:
        raise Conflict("outdoor route blocked", anchor, door) from exc


def outside(footprint, anchor, door, parcel=None):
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
            route = visibility(inflated, anchor, staging, parcel) + [door]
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
            door["path"] = outside(
                footprint, anchors(project)[door["anchor"]], door["point"], redline(project)
            )
    plan["exterior"] = "wall_and_column_clearance"
    issues = exterior_errors(project, plan)
    if issues:
        raise Conflict("invalid approach", *issues)
    return plan


def prepare(project, org, plan, pitch, previous):
    boxes = plan["boxes"]
    footprint = union_all([box(*r) for r in boxes.values()])
    if footprint.geom_type != "Polygon":
        raise Conflict("disconnected footprint")
    if plan.get("assembly") and footprint.interiors and not plan.get("court"):
        raise Conflict("enclosed gap")
    plan["pitch"] = pitch
    avoid = [set(), set()]
    if project.get("campus"):
        for k, r in boxes.items():
            if plan["kinds"][k] == "corridor":
                dim = int(r[2] - r[0] > r[3] - r[1])
                avoid[dim].add(tuple(r[dim::2]))
    plan["grid"] = (
        previous["grid"]
        if previous
        else [axis([x for r in boxes.values() for x in r[i::2]], pitch, avoid[i]) for i in range(2)]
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
        if previous and plan.get("skeleton") and kind == "open":
            for prior in previous["doors"]:
                if prior["kind"] == kind and prior["a"] == a and prior["b"] == b and prior["axis"] == dim:
                    offsets.insert(0, prior["point"][1 - dim] - mid)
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

    return footprint, fit, join


def detail(project, org, plan, pitch, previous):
    from .interfaces import connect

    connect(project, org, plan, *prepare(project, org, plan, pitch, previous))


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
                        face = approach_face(project, key)
                        cost = int(face % 2 != dim or rect[face] != val)
                        if origin:
                            # Keep the internal disposal run short.
                            cost += 3 * dist(mid, origin)
                        choices.append((cost, a, (dim, val, l, h)))
        for _, a, wall in sorted(choices):
            try:
                d = fit(a, "@" + role, wall, "entry", width)
            except Conflict:
                continue
            d.update(anchor=key, path=visibility(footprint, anchor, d["point"], redline(project)))
            plan["entries"][role] = dict(anchor=key, space=a)
            return
        raise Conflict("no exterior interface", key, role)

    return gate


def join_with_clearance(join, a, b, kind, nominal):
    for width in dict.fromkeys([nominal, min(nominal, 1.3), 1.05, 0.9]):
        try:
            return join(a, b, kind, width)
        except Conflict:
            continue
    raise Conflict("opening obstructed", a, b)
